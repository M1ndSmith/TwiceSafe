"""SQLite oracle snapshots and reset."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from twicesafe.oracles.sqlite import SqliteOracle


async def test_sqlite_oracle_reset_clears_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "tickets.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO tickets (title) VALUES ('repeat-delivery')")
        conn.commit()
    oracle = SqliteOracle(db_path)
    before = await oracle.effects()
    assert len(before) == 1
    await oracle.reset()
    after = await oracle.effects()
    assert after == []
