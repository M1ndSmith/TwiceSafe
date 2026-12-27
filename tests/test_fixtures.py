"""Prove the four SQLite fixture servers behave as described."""

from __future__ import annotations

import asyncio
import sqlite3
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
SERVERS = ROOT / "fixtures" / "servers"
TITLE = "repeat-delivery"


def _server_params(script: str, db_path: Path) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=[str(SERVERS / script)],
        env={"TWICESAFE_DB": str(db_path)},
    )


def _ticket_count(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    with sqlite3.connect(db_path) as conn:
        try:
            row = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()
        except sqlite3.OperationalError:
            return 0
    if row is None:
        return 0
    return int(row[0])


@asynccontextmanager
async def _client(script: str, db_path: Path) -> AsyncIterator[Client]:
    async with Client(_server_params(script, db_path)) as client:
        listed = await client.list_tools()
        names = [tool.name for tool in listed.tools]
        assert "create_ticket" in names
        yield client


async def _create(client: Client, title: str = TITLE) -> None:
    result = await client.call_tool("create_ticket", {"title": title})
    assert result.is_error is False


async def test_always_duplicates_inserts_on_every_call(tmp_path: Path) -> None:
    db_path = tmp_path / "always.db"
    async with _client("always_duplicates.py", db_path) as client:
        await _create(client)
        await _create(client)
    assert _ticket_count(db_path) == 2


async def test_memory_dedup_holds_until_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "memory.db"
    async with _client("memory_dedup.py", db_path) as client:
        await _create(client)
        await _create(client)
        assert _ticket_count(db_path) == 1
    async with _client("memory_dedup.py", db_path) as client:
        await _create(client)
    assert _ticket_count(db_path) == 2


async def test_durable_unique_survives_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "durable.db"
    async with _client("durable_unique.py", db_path) as client:
        await _create(client)
        await _create(client)
        assert _ticket_count(db_path) == 1
    async with _client("durable_unique.py", db_path) as client:
        await _create(client)
    assert _ticket_count(db_path) == 1


async def test_race_check_insert_sequential_repeat_is_single(tmp_path: Path) -> None:
    db_path = tmp_path / "race-seq.db"
    async with _client("race_check_insert.py", db_path) as client:
        await _create(client)
        await _create(client)
    assert _ticket_count(db_path) == 1


async def test_race_check_insert_concurrent_calls_can_duplicate(tmp_path: Path) -> None:
    duplicated = False
    for attempt in range(20):
        db_path = tmp_path / f"race-{attempt}.db"
        async with _client("race_check_insert.py", db_path) as client:
            await asyncio.gather(_create(client), _create(client))
        if _ticket_count(db_path) > 1:
            duplicated = True
            break
    assert duplicated, "check-then-insert race never produced a duplicate"


@pytest.mark.parametrize(
    "script",
    [
        "always_duplicates.py",
        "memory_dedup.py",
        "durable_unique.py",
        "race_check_insert.py",
    ],
)
async def test_fixture_lists_create_ticket(script: str, tmp_path: Path) -> None:
    db_path = tmp_path / f"{script}.db"
    async with _client(script, db_path):
        pass
