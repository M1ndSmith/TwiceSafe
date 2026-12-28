"""Fixture MCP server that POSTs to a local fake API on every create_ticket call."""

from __future__ import annotations

import json
import os
from urllib.request import Request, urlopen

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

mcp = MCPServer("http_always_duplicates")


def _endpoint() -> str:
    raw = os.environ.get("TWICESAFE_HTTP_URL")
    if not raw:
        raise RuntimeError("TWICESAFE_HTTP_URL is not set")
    return raw


@mcp.tool(
    annotations=ToolAnnotations(read_only_hint=False, idempotent_hint=False),
)
def create_ticket(title: str) -> dict[str, str]:
    payload = json.dumps({"title": title}).encode("utf-8")
    request = Request(
        _endpoint(),
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=2) as response:
        if response.status != 200:
            raise RuntimeError(f"fake API returned {response.status}")
    return {"title": title}


if __name__ == "__main__":
    mcp.run()
