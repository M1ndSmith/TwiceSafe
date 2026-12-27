"""SQLite oracle that treats each tickets row as one effect."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from twicesafe.oracle import Effect


class SqliteOracle:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    async def reset(self) -> None:
        if self._db_path.exists():
            self._db_path.unlink()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
            )
            conn.commit()

    async def effects(self) -> list[Effect]:
        if not self._db_path.exists():
            return []
        with sqlite3.connect(self._db_path) as conn:
            try:
                rows = conn.execute("SELECT id, title FROM tickets ORDER BY id").fetchall()
            except sqlite3.OperationalError:
                return []
        effects: list[Effect] = []
        for row_id, title in rows:
            ticket_id = int(row_id)
            ticket_title = str(title)
            effects.append(
                Effect(
                    key=f"{ticket_id}:{ticket_title}",
                    data={"id": ticket_id, "title": ticket_title},
                )
            )
        return effects
