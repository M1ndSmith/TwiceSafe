"""Fixture MCP server that skips a repeated title already stored in SQLite."""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from ticket_list import ticket_listing

mcp = MCPServer("memory_dedup")
_seen_titles: set[str] = set()
_seen_lock = threading.Lock()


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
    annotations=ToolAnnotations(read_only_hint=False, idempotent_hint=True),
)
def create_ticket(title: str) -> dict[str, str | int | bool]:
    with _seen_lock:
        if title in _seen_titles:
            return {"title": title, "inserted": False}
        with _connect() as conn:
            existing = conn.execute(
                "SELECT id FROM tickets WHERE title = ?", (title,)
            ).fetchone()
            if existing is not None:
                _seen_titles.add(title)
                return {"id": int(existing[0]), "title": title, "inserted": False}
            cursor = conn.execute("INSERT INTO tickets (title) VALUES (?)", (title,))
            conn.commit()
            ticket_id = cursor.lastrowid
        if ticket_id is None:
            raise RuntimeError("insert did not produce a row id")
        _seen_titles.add(title)
        return {"id": ticket_id, "title": title, "inserted": True}


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
)
def list_tickets() -> dict[str, object]:
    return ticket_listing(_connect)


if __name__ == "__main__":
    from run_mcp import run_fixture

    run_fixture(mcp)
