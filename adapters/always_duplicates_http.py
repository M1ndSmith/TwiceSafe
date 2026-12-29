"""HTTP adapter for the always_duplicates fixture server."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "fixtures" / "servers" / "always_duplicates.py"
TITLE = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    db_path = work_dir / "tickets.db"
    return {
        "name": "always_duplicates_http",
        "transport": "streamable-http",
        "url": f"http://127.0.0.1:{port}/mcp",
        "command": [sys.executable, str(SERVER)],
        "env": {
            "TWICESAFE_DB": str(db_path),
            "TWICESAFE_TRANSPORT": "streamable-http",
            "TWICESAFE_PORT": str(port),
        },
        "tool": "create_ticket",
        "arguments": {"title": TITLE},
        "db_path": db_path,
        "expected_title": TITLE,
        "expected_count": 1,
        "idempotent_hint": False,
    }
