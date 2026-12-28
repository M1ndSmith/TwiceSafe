"""Adapter for @modelcontextprotocol/server-memory create_entities."""

from __future__ import annotations

from pathlib import Path

IMAGE = "twicesafe-m4:local"
VERSION = "2.2.4"
MARKER = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    memory_file = work_dir / "memory.jsonl"
    return {
        "name": "memory_create_entities",
        "command": ["mcp-server-memory"],
        "env": {"MEMORY_FILE_PATH": str(memory_file)},
        "tool": "create_entities",
        "arguments": {
            "entities": [
                {
                    "name": MARKER,
                    "entityType": "probe",
                    "observations": ["created"],
                }
            ]
        },
        "oracle": "filesystem",
        "oracle_config": {"root": str(work_dir), "marker": MARKER},
        "expected_match": {"marker": MARKER},
        "expected_count": 1,
        "idempotent_hint": True,
        "work_dir": str(work_dir),
        "isolate": {"image": IMAGE, "network": []},
        "package": f"@modelcontextprotocol/server-memory@{VERSION}",
    }
