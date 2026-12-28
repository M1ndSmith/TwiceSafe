"""Adapter for mcp-memory-keeper context_save."""

from __future__ import annotations

from pathlib import Path

IMAGE = "twicesafe-m4:local"
VERSION = "0.14.1"
MARKER = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    return {
        "name": "memory_keeper_save",
        "command": ["mcp-memory-keeper"],
        "env": {"DATA_DIR": str(work_dir), "HOME": str(work_dir)},
        "tool": "context_save",
        "arguments": {"key": MARKER, "value": MARKER, "category": "note"},
        "oracle": "sqlite",
        "oracle_config": {
            "table": "context_items",
            "id_column": "id",
            "title_column": "key",
        },
        "db_path": work_dir / "context.db",
        "expected_title": MARKER,
        "expected_count": 1,
        "idempotent_hint": False,
        "work_dir": str(work_dir),
        "isolate": {"image": IMAGE, "network": []},
        "package": f"mcp-memory-keeper@{VERSION}",
    }
