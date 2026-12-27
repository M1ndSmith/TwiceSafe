"""Load an executable Python adapter from a filesystem path."""

from __future__ import annotations

import importlib.util
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from urllib.parse import urlparse

from twicesafe.oracles.sqlite import SqliteOracle
from twicesafe.scenarios import Adapter


def is_adapter_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https", "file"}


def load_adapter(path: Path, work_dir: Path) -> Adapter:
    module = _load_module(path)
    load = getattr(module, "load", None)
    if not callable(load):
        raise RuntimeError(f"adapter {path} has no load(work_dir)")
    raw = load(work_dir)
    if not isinstance(raw, dict):
        raise TypeError(f"adapter {path} load() must return a mapping")
    return _adapter_from_mapping(path, raw)


def _load_module(path: Path) -> ModuleType:
    resolved = path.resolve()
    spec = importlib.util.spec_from_file_location(
        f"twicesafe_adapter_{resolved.stem}",
        resolved,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load adapter {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _adapter_from_mapping(path: Path, raw: Mapping[str, object]) -> Adapter:
    command = raw.get("command")
    env = raw.get("env")
    arguments = raw.get("arguments")
    if (
        not isinstance(command, list)
        or not isinstance(env, dict)
        or not isinstance(arguments, dict)
    ):
        raise TypeError(f"adapter {path} returned invalid launch fields")
    db_path = Path(str(raw["db_path"]))
    key_arg = raw.get("idempotency_key_arg")
    return Adapter(
        name=str(raw["name"]),
        command=tuple(str(part) for part in command),
        env={str(key): str(value) for key, value in env.items()},
        tool=str(raw["tool"]),
        arguments=dict(arguments),
        oracle=SqliteOracle(db_path),
        expected_title=str(raw["expected_title"]),
        expected_count=_as_int(raw["expected_count"]),
        idempotent_hint=bool(raw["idempotent_hint"]),
        idempotency_key_arg=None if key_arg is None else str(key_arg),
        key_honoured=bool(raw.get("key_honoured", False)),
    )


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("expected_count must be an int")
    return value
