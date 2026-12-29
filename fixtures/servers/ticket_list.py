"""Read ticket rows for the fixture list_tickets tool."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable


def ticket_listing(connect: Callable[[], sqlite3.Connection]) -> dict[str, object]:
    with connect() as conn:
        rows = conn.execute("SELECT id, title FROM tickets ORDER BY id").fetchall()
    tickets = [{"id": int(row[0]), "title": str(row[1])} for row in rows]
    return {"count": len(tickets), "tickets": tickets}
