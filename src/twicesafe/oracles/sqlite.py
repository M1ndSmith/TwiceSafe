"""SQLite oracle that treats each matching row as one effect."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from twicesafe.oracle import Effect

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class SqliteOracle:
    def __init__(
        self,
        db_path: Path,
        *,
        table: str = "tickets",
        id_column: str = "id",
        title_column: str = "title",
    ) -> None:
        self._db_path = db_path
        self._table = _ident(table)
        self._id_column = _ident(id_column)
        self._title_column = _ident(title_column)

    async def reset(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = Path(str(self._db_path) + suffix) if suffix else self._db_path
            if path.exists():
                path.unlink()

    async def effects(self) -> list[Effect]:
        if not self._db_path.exists():
            return []
        query = (
            f"SELECT {self._id_column}, {self._title_column} "
            f"FROM {self._table} ORDER BY {self._id_column}"
        )
        with sqlite3.connect(self._db_path) as conn:
            try:
                rows = conn.execute(query).fetchall()
            except sqlite3.OperationalError:
                return []
        effects: list[Effect] = []
        for row_id, title in rows:
            ticket_id: int | str
            raw_id = str(row_id)
            ticket_id = int(raw_id) if raw_id.isdigit() else raw_id
            ticket_title = str(title)
            effects.append(
                Effect(
                    key=f"{ticket_id}:{ticket_title}",
                    data={"id": ticket_id, "title": ticket_title},
                )
            )
        return effects


def _ident(value: str) -> str:
    if not _IDENT.match(value):
        raise ValueError(f"invalid SQLite identifier: {value}")
    return value
