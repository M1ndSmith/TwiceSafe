"""Fixture MCP server that keeps one ticket per title across process restarts."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from ticket_list import ticket_listing

mcp = MCPServer("durable_unique")


def _db_path() -> Path:
    raw = os.environ.get("TWICESAFE_DB")
    if not raw:
        raise RuntimeError("TWICESAFE_DB is not set")
    return Path(raw)


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS tickets ("
        "id INTEGER PRIMARY KEY, title TEXT NOT NULL UNIQUE)"
    )
    conn.commit()
    return conn


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=False, idempotent_hint=True),
)
def create_ticket(title: str) -> dict[str, str | int | bool]:
    with _connect() as conn:
        cursor = conn.execute("INSERT OR IGNORE INTO tickets (title) VALUES (?)", (title,))
        conn.commit()
        inserted = cursor.rowcount == 1
        row = conn.execute("SELECT id FROM tickets WHERE title = ?", (title,)).fetchone()
    if row is None:
        raise RuntimeError("ticket row missing after insert")
    return {"id": int(row[0]), "title": title, "inserted": inserted}


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
)
def list_tickets() -> dict[str, object]:
    return ticket_listing(_connect)


if __name__ == "__main__":
    from run_mcp import run_fixture

    run_fixture(mcp)
