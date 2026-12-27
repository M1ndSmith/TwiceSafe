"""Adapter for the race_check_insert fixture server."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "fixtures" / "servers" / "race_check_insert.py"
TITLE = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    db_path = work_dir / "tickets.db"
    return {
        "name": "race_check_insert",
        "command": [sys.executable, str(SERVER)],
        "env": {"TWICESAFE_DB": str(db_path)},
        "tool": "create_ticket",
        "arguments": {"title": TITLE},
        "db_path": db_path,
        "expected_title": TITLE,
        "expected_count": 1,
        "idempotent_hint": True,
    }
