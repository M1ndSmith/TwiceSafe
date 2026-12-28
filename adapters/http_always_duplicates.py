"""Adapter for the local HTTP-writing fixture server."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "fixtures" / "servers" / "http_always_duplicates.py"
MARKER = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    return {
        "name": "http_always_duplicates",
        "command": [sys.executable, str(SERVER)],
        "env": {},
        "tool": "create_ticket",
        "arguments": {"title": MARKER},
        "oracle": "httplog",
        "oracle_config": {"marker": MARKER},
        "expected_match": {"marker": MARKER},
        "expected_count": 1,
        "idempotent_hint": False,
        "work_dir": str(work_dir),
    }
