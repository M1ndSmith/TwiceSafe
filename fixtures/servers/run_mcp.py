"""Start a fixture MCP server on stdio or localhost Streamable HTTP."""

from __future__ import annotations

import os

from mcp.server import MCPServer


def run_fixture(mcp: MCPServer) -> None:
    if os.environ.get("TWICESAFE_TRANSPORT") == "streamable-http":
        port = int(os.environ["TWICESAFE_PORT"])
        mcp.run(transport="streamable-http", host="127.0.0.1", port=port)
        return
    mcp.run()
