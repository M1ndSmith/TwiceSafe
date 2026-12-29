"""Independent SQLite effect counter for the detection benchmark."""

from __future__ import annotations

import sqlite3
from pathlib import Path

TITLE = "repeat-delivery"


def count_tickets(db_path: Path, *, title: str | None = TITLE, prefix: str | None = None) -> int:
    if not db_path.exists():
        return 0
    with sqlite3.connect(db_path) as conn:
        try:
            if prefix is not None:
                row = conn.execute(
                    "SELECT COUNT(*) FROM tickets WHERE title = ? OR title LIKE ?",
                    (prefix, prefix + "-%"),
                ).fetchone()
            elif title is None:
                row = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM tickets WHERE title = ?",
                    (title,),
                ).fetchone()
        except sqlite3.OperationalError:
            return 0
    if row is None:
        return 0
    return int(row[0])


def count_title_groups(db_path: Path, *, prefix: str = TITLE) -> list[tuple[str, int, int]]:
    """Return (title, count, max_id) groups whose title is prefix or prefix-tag."""
    if not db_path.exists():
        return []
    with sqlite3.connect(db_path) as conn:
        try:
            rows = conn.execute(
                "SELECT title, COUNT(*), MAX(id) FROM tickets "
                "WHERE title = ? OR title LIKE ? GROUP BY title ORDER BY MAX(id)",
                (prefix, prefix + "-%"),
            ).fetchall()
        except sqlite3.OperationalError:
            return []
    return [(str(title), int(count), int(max_id)) for title, count, max_id in rows]


def ground_truth(count: int) -> str:
    if count > 1:
        return "duplicated"
    if count == 1:
        return "single"
    return "missing"
