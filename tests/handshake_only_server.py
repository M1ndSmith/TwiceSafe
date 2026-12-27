"""Handshake-era stdio stub that rejects server/discover and speaks initialize."""

from __future__ import annotations

import json
import sys
from typing import Any


def _write(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _error(request_id: object, code: int, message: str) -> None:
    _write({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def main() -> None:
    initialized = False
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        message = json.loads(line)
        method = message.get("method")
        request_id = message.get("id")
        if method == "server/discover":
            _error(request_id, -32601, "Method not found")
            continue
        if method == "initialize":
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "handshake-only", "version": "0.0.0"},
                    },
                }
            )
            continue
        if method == "notifications/initialized":
            initialized = True
            continue
        if method == "notifications/cancelled":
            continue
        if not initialized:
            if request_id is not None:
                _error(request_id, -32002, "Server not initialized")
            continue
        if method == "tools/list":
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "tools": [
                            {
                                "name": "create_ticket",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"title": {"type": "string"}},
                                    "required": ["title"],
                                },
                            }
                        ]
                    },
                }
            )
            continue
        if method == "tools/call":
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [{"type": "text", "text": "ok"}],
                        "isError": False,
                    },
                }
            )
            continue
        if request_id is not None:
            _error(request_id, -32601, "Method not found")


if __name__ == "__main__":
    main()
