"""Adapter for basic-memory bm_write."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

IMAGE = "twicesafe-m4:local"
VERSION = "1.1.0"
MARKER = "repeat-delivery"
PROJECT = "twicesafe"


def load(work_dir: Path) -> dict[str, object]:
    notes = work_dir / "notes"
    notes.mkdir(parents=True, exist_ok=True)
    db_path = work_dir / ".basic-memory" / "memory.db"
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            f"{work_dir}:{work_dir}",
            "-e",
            f"HOME={work_dir}",
            "-e",
            "FASTEMBED_CACHE_PATH=/opt/fastembed_cache",
            "-e",
            "BASIC_MEMORY_SEMANTIC_EMBEDDING_CACHE_DIR=/opt/fastembed_cache",
            IMAGE,
            "basic-memory",
            "project",
            "add",
            "--local",
            PROJECT,
            str(notes),
        ],
        check=True,
        capture_output=True,
    )
    return {
        "name": "basic_memory_write",
        "command": ["basic-memory", "mcp"],
        "env": {
            "HOME": str(work_dir),
            "FASTEMBED_CACHE_PATH": "/opt/fastembed_cache",
            "BASIC_MEMORY_SEMANTIC_EMBEDDING_CACHE_DIR": "/opt/fastembed_cache",
        },
        "tool": "bm_write",
        "arguments": {
            "project": PROJECT,
            "title": "probe-note",
            "directory": "/",
            "content": MARKER,
        },
        "oracle": "filesystem",
        "oracle_config": {
            "root": str(notes),
            "marker": MARKER,
            "reset_paths": [
                str(db_path),
                str(db_path) + "-wal",
                str(db_path) + "-shm",
                str(db_path) + "-journal",
            ],
        },
        "expected_match": {"marker": MARKER},
        "expected_count": 1,
        "idempotent_hint": False,
        "work_dir": str(work_dir),
        "isolate": {"image": IMAGE, "network": []},
        "package": f"basic-memory=={VERSION}",
    }
