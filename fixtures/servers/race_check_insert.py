"""Fixture MCP server whose check-then-insert path can duplicate under concurrency."""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from ticket_list import ticket_listing

mcp = MCPServer("race_check_insert")
_RACE_DELAY_SECONDS = 0.25


def _db_path() -> Path:
    raw = os.environ.get("TWICESAFE_DB")
    if not raw:
        raise RuntimeError("TWICESAFE_DB is not set")
    return Path(raw)


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5.0)
    conn.isolation_level = None
    conn.execute(
        "CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
    )
    return conn


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=False, idempotent_hint=True),
)
def create_ticket(title: str) -> dict[str, str | int | bool]:
    with _connect() as conn:
        existing = conn.execute(
            "SELECT id FROM tickets WHERE title = ?", (title,)
        ).fetchone()
        time.sleep(_RACE_DELAY_SECONDS)
        if existing is not None:
            return {"id": int(existing[0]), "title": title, "inserted": False}
        cursor = conn.execute("INSERT INTO tickets (title) VALUES (?)", (title,))
        ticket_id = cursor.lastrowid
    if ticket_id is None:
        raise RuntimeError("insert did not produce a row id")
    return {"id": ticket_id, "title": title, "inserted": True}


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
)
def list_tickets() -> dict[str, object]:
    return ticket_listing(_connect)


if __name__ == "__main__":
    from run_mcp import run_fixture

    run_fixture(mcp)
