"""Fixture MCP server that honours an idempotency key when one is supplied."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from ticket_list import ticket_listing

from twicesafe.idempotent import SqliteIdempotencyStore, idempotent

mcp = MCPServer("keyed_idempotent")
_store: SqliteIdempotencyStore | None = None
_wrapped: Callable[..., dict[str, str | int]] | None = None


def _db_path() -> Path:
    raw = os.environ.get("TWICESAFE_DB")
    if not raw:
        raise RuntimeError("TWICESAFE_DB is not set")
    return Path(raw)


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
    )
    conn.commit()
    return conn


def _insert(title: str) -> dict[str, str | int]:
    with _connect() as conn:
        cursor = conn.execute("INSERT INTO tickets (title) VALUES (?)", (title,))
        conn.commit()
        ticket_id = cursor.lastrowid
    if ticket_id is None:
        raise RuntimeError("insert did not produce a row id")
    return {"id": ticket_id, "title": title}


def _keyed_insert(title: str, key: str) -> dict[str, str | int]:
    return _insert(title)


def _keyed() -> Callable[..., dict[str, str | int]]:
    global _store, _wrapped
    if _wrapped is None:
        _store = SqliteIdempotencyStore(_db_path())
        _wrapped = idempotent(_store, key_arg="key")(_keyed_insert)
    return _wrapped


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=False, idempotent_hint=False),
)
def create_ticket(title: str, idempotency_key: str | None = None) -> dict[str, str | int]:
    if idempotency_key is None:
        return _insert(title)
    return _keyed()(title, key=idempotency_key)


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
)
def list_tickets() -> dict[str, object]:
    return ticket_listing(_connect)


if __name__ == "__main__":
    from run_mcp import run_fixture

    run_fixture(mcp)
