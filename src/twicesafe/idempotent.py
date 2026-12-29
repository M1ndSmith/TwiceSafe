"""SQLite-backed idempotency helper. This is at-least-once, not exactly-once."""

from __future__ import annotations

import functools
import inspect
import json
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import ParamSpec, TypeVar, cast

P = ParamSpec("P")
R = TypeVar("R")


class IdempotencyConflict(Exception):
    """Raised when the same key is reused with different arguments."""


class SqliteIdempotencyStore:
    def __init__(
        self,
        path: Path,
        *,
        ttl_seconds: float | None = None,
        crash_before_record: bool = False,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._path = path
        self.ttl_seconds = ttl_seconds
        self.crash_before_record = crash_before_record
        self._clock = time.time if clock is None else clock
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            self._ensure_schema(conn)

    def lookup(self, key: str, args_hash: str) -> object | None:
        now = self._clock()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT args_hash, result_json, created_at FROM records WHERE key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            stored_hash, result_json, created_at = row
            if self._expired(float(created_at), now):
                conn.execute("DELETE FROM records WHERE key = ?", (key,))
                conn.commit()
                return None
            if str(stored_hash) != args_hash:
                raise IdempotencyConflict(
                    f"idempotency key {key!r} was reused with different arguments"
                )
            loaded: object = json.loads(str(result_json))
            return loaded

    def record(self, key: str, args_hash: str, result: object) -> None:
        payload = json.dumps(result, sort_keys=True, separators=(",", ":"))
        now = self._clock()
        with self._lock, self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO records (key, args_hash, result_json, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (key, args_hash, payload, now),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                conn.rollback()
                row = conn.execute(
                    "SELECT args_hash, result_json, created_at FROM records WHERE key = ?",
                    (key,),
                ).fetchone()
                if row is None:
                    raise
                stored_hash, result_json, created_at = row
                if self._expired(float(created_at), now):
                    conn.execute("DELETE FROM records WHERE key = ?", (key,))
                    conn.execute(
                        "INSERT INTO records (key, args_hash, result_json, created_at) "
                        "VALUES (?, ?, ?, ?)",
                        (key, args_hash, payload, now),
                    )
                    conn.commit()
                    return
                if str(stored_hash) != args_hash:
                    raise IdempotencyConflict(
                        f"idempotency key {key!r} was reused with different arguments"
                    ) from None

    def _expired(self, created_at: float, now: float) -> bool:
        if self.ttl_seconds is None:
            return False
        return now - created_at >= self.ttl_seconds

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path, timeout=5.0, check_same_thread=False)
        conn.isolation_level = None
        self._ensure_schema(conn)
        return conn

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS records ("
            "key TEXT PRIMARY KEY, "
            "args_hash TEXT NOT NULL, "
            "result_json TEXT NOT NULL, "
            "created_at REAL NOT NULL)"
        )


def fingerprint(arguments: Mapping[str, object]) -> str:
    return json.dumps(dict(arguments), sort_keys=True, separators=(",", ":"), default=str)


def idempotent(
    store: SqliteIdempotencyStore, *, key_arg: str
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        signature = inspect.signature(fn)

        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            arguments = dict(bound.arguments)
            if key_arg not in arguments or arguments[key_arg] is None:
                return fn(*args, **kwargs)
            key = str(arguments.pop(key_arg))
            args_hash = fingerprint(arguments)
            cached = store.lookup(key, args_hash)
            if cached is not None:
                return cast(R, cached)
            result = fn(*args, **kwargs)
            if store.crash_before_record:
                raise RuntimeError("crash before record")
            store.record(key, args_hash, result)
            replay = store.lookup(key, args_hash)
            if replay is not None:
                return cast(R, replay)
            return result

        return wrapper

    return decorator
