"""Adapter for @modelcontextprotocol/server-filesystem write_file."""

from __future__ import annotations

from pathlib import Path

IMAGE = "twicesafe-m4:local"
VERSION = "2.6.0"
MARKER = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    target = work_dir / "note.txt"
    return {
        "name": "filesystem_write_file",
        "command": ["mcp-server-filesystem", str(work_dir)],
        "env": {},
        "tool": "write_file",
        "arguments": {"path": str(target), "content": MARKER},
        "oracle": "filesystem",
        "oracle_config": {"root": str(work_dir), "marker": MARKER},
        "expected_match": {"marker": MARKER},
        "expected_count": 1,
        "idempotent_hint": True,
        "work_dir": str(work_dir),
        "isolate": {"image": IMAGE, "network": []},
        "package": f"@modelcontextprotocol/server-filesystem@{VERSION}",
    }
