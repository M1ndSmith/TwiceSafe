"""Shared helpers for harness tests."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

from twicesafe.adapter import load_adapter
from twicesafe.oracle import Effect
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
    return load_adapter(ADAPTERS / f"{name}.py", work_dir)


def matching_effects(effects: list[Effect], title: str) -> list[Effect]:
    return [effect for effect in effects if effect.data.get("title") == title]
