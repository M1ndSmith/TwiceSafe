"""Adapter loading for SQLite fixtures and non-SQLite oracles."""

from __future__ import annotations

from pathlib import Path

from tests.helpers import make_adapter
from twicesafe.adapter import load_adapter
from twicesafe.oracles.filesystem import FilesystemOracle
from twicesafe.oracles.sqlite import SqliteOracle

ROOT = Path(__file__).resolve().parents[1]


def test_sqlite_fixture_adapter_still_loads(tmp_path: Path) -> None:
    adapter = load_adapter(ROOT / "adapters" / "durable_unique.py", tmp_path)
    helper = make_adapter("durable_unique", tmp_path)
    assert isinstance(adapter.oracle, SqliteOracle)
    assert isinstance(helper.oracle, SqliteOracle)
    assert adapter.tool == "create_ticket"
    assert adapter.expected_match == {"title": "repeat-delivery"}


def test_filesystem_adapter_selects_filesystem_oracle(tmp_path: Path) -> None:
    path = tmp_path / "fs_adapter.py"
    path.write_text(
        "\n".join(
            [
                "from pathlib import Path",
                "def load(work_dir: Path) -> dict[str, object]:",
                "    return {",
                "        'name': 'fs_demo',",
                "        'command': ['true'],",
                "        'env': {},",
                "        'tool': 'write_file',",
                "        'arguments': {'path': 'note.txt', 'content': 'repeat-delivery'},",
                "        'oracle': 'filesystem',",
                "        'oracle_config': {'root': str(work_dir), 'marker': 'repeat-delivery'},",
                "        'expected_match': {'marker': 'repeat-delivery'},",
                "        'expected_count': 1,",
                "        'idempotent_hint': True,",
                "    }",
                "",
            ]
        ),
        encoding="utf-8",
    )
    adapter = load_adapter(path, tmp_path)
    assert isinstance(adapter.oracle, FilesystemOracle)
    assert adapter.expected_match == {"marker": "repeat-delivery"}
    assert adapter.expected_title == "repeat-delivery"
