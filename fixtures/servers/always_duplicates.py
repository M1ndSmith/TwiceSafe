"""Fixture MCP server that inserts a new ticket on every create_ticket call."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from ticket_list import ticket_listing

mcp = MCPServer("always_duplicates")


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
        "CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)"
    )
    conn.commit()
    return conn


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=False, idempotent_hint=False),
)
def create_ticket(title: str) -> dict[str, str | int]:
    with _connect() as conn:
        cursor = conn.execute("INSERT INTO tickets (title) VALUES (?)", (title,))
        conn.commit()
        ticket_id = cursor.lastrowid
    if ticket_id is None:
        raise RuntimeError("insert did not produce a row id")
    return {"id": ticket_id, "title": title}


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
)
def list_tickets() -> dict[str, object]:
    return ticket_listing(_connect)


if __name__ == "__main__":
    from run_mcp import run_fixture

    run_fixture(mcp)
