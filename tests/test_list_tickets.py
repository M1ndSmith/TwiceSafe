"""Read-only list_tickets on the SQLite fixture servers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
SERVERS = ROOT / "fixtures" / "servers"
TITLE = "repeat-delivery"
SCRIPTS = (
    "always_duplicates.py",
    "memory_dedup.py",
    "durable_unique.py",
    "race_check_insert.py",
    "keyed_idempotent.py",
)


def _params(script: str, db_path: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[str(SERVERS / script)],
        env={"TWICESAFE_DB": str(db_path)},
    )


@pytest.mark.parametrize("script", SCRIPTS)
async def test_list_tickets_starts_empty_and_does_not_write(script: str, tmp_path: Path) -> None:
    db_path = tmp_path / f"{script}.db"
    async with Client(_params(script, db_path)) as client:
        listed = await client.list_tools()
        names = [tool.name for tool in listed.tools]
        assert "list_tickets" in names
        empty = await client.call_tool("list_tickets", {})
        assert empty.is_error is False
        assert empty.structured_content == {"count": 0, "tickets": []}
        created = await client.call_tool("create_ticket", {"title": TITLE})
        assert created.is_error is False
        after = await client.call_tool("list_tickets", {})
        assert after.is_error is False
        payload = after.structured_content
        assert payload is not None
        assert payload["count"] == 1
        tickets = payload["tickets"]
        assert isinstance(tickets, list)
        assert tickets[0]["title"] == TITLE
        again = await client.call_tool("list_tickets", {})
        assert again.structured_content == payload
