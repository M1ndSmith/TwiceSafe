"""Shared helpers for M2 harness tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

from twicesafe.oracle import Effect
from twicesafe.oracles.sqlite import SqliteOracle
from twicesafe.scenarios import Adapter

ROOT = Path(__file__).resolve().parents[1]
ADAPTERS = ROOT / "adapters"
HANDSHAKE_SERVER = Path(__file__).resolve().parent / "handshake_only_server.py"

FIXTURE_NAMES = (
    "always_duplicates",
    "memory_dedup",
    "durable_unique",
    "race_check_insert",
)


def load_adapter_module(name: str) -> ModuleType:
    path = ADAPTERS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"adapters.{name}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load adapter {name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_adapter(name: str, work_dir: Path) -> Adapter:
    raw = load_adapter_module(name).load(work_dir)
    db_path = Path(str(raw["db_path"]))
    command = raw["command"]
    env = raw["env"]
    arguments = raw["arguments"]
    if (
        not isinstance(command, list)
        or not isinstance(env, dict)
        or not isinstance(arguments, dict)
    ):
        raise TypeError(f"adapter {name} returned invalid launch fields")
    return Adapter(
        name=str(raw["name"]),
        command=tuple(str(part) for part in command),
        env={str(key): str(value) for key, value in env.items()},
        tool=str(raw["tool"]),
        arguments=dict(arguments),
        oracle=SqliteOracle(db_path),
        expected_title=str(raw["expected_title"]),
        expected_count=int(raw["expected_count"]),
        idempotent_hint=bool(raw["idempotent_hint"]),
    )


def matching_effects(effects: list[Effect], title: str) -> list[Effect]:
    return [effect for effect in effects if effect.data.get("title") == title]
