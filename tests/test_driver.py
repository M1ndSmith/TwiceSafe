"""Driver connects, lists tools, and speaks both protocol eras."""

from __future__ import annotations

import sys
from pathlib import Path

from tests.helpers import HANDSHAKE_SERVER, make_adapter
from twicesafe.driver import Driver


async def test_auto_mode_lists_create_ticket(tmp_path: Path) -> None:
    adapter = make_adapter("always_duplicates", tmp_path)
    async with Driver(adapter.command, adapter.env) as driver:
        assert driver.era == "modern"
        tools = await driver.list_tools()
        assert "create_ticket" in [tool.name for tool in tools]
        delivery = await driver.call_tool(adapter.tool, adapter.arguments)
        assert delivery.request_id is not None
        assert delivery.is_error is False


async def test_handshake_only_server_falls_back_to_initialize() -> None:
    command = (sys.executable, str(HANDSHAKE_SERVER))
    async with Driver(command, {}) as driver:
        assert driver.era == "handshake"
        assert driver.protocol_version == "2025-11-25"
        tools = await driver.list_tools()
        assert "create_ticket" in [tool.name for tool in tools]
        delivery = await driver.call_tool("create_ticket", {"title": "repeat-delivery"})
        assert delivery.is_error is False
