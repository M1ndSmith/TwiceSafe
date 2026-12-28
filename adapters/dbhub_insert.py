"""Adapter for @bytebase/dbhub execute_sql INSERT against a temp SQLite file."""

from __future__ import annotations

from pathlib import Path

IMAGE = "twicesafe-m4:local"
VERSION = "2.9.0"
MARKER = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    db_path = work_dir / "dbhub.db"
    sql = (
        "CREATE TABLE IF NOT EXISTS tickets "
        "(id INTEGER PRIMARY KEY, title TEXT NOT NULL); "
        f"INSERT INTO tickets (title) VALUES ('{MARKER}');"
    )
    return {
        "name": "dbhub_insert",
        "command": ["dbhub", "--dsn", f"sqlite:///{db_path}"],
        "env": {},
        "tool": "execute_sql",
        "arguments": {"sql": sql},
        "oracle": "sqlite",
        "db_path": db_path,
        "expected_title": MARKER,
        "expected_count": 1,
        "idempotent_hint": False,
        "work_dir": str(work_dir),
        "isolate": {"image": IMAGE, "network": []},
        "package": f"@bytebase/dbhub@{VERSION}",
    }
