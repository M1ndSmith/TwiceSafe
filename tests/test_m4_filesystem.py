"""Filesystem oracle snapshots marker occurrences."""

from __future__ import annotations

from pathlib import Path

from twicesafe.oracles.filesystem import FilesystemOracle


async def test_filesystem_overwrite_counts_one_marker(tmp_path: Path) -> None:
    oracle = FilesystemOracle(tmp_path, marker="repeat-delivery")
    await oracle.reset()
    target = tmp_path / "note.txt"
    target.write_text("repeat-delivery", encoding="utf-8")
    first = await oracle.effects()
    target.write_text("repeat-delivery", encoding="utf-8")
    second = await oracle.effects()
    assert len(first) == 1
    assert len(second) == 1
    assert first[0].data["marker"] == "repeat-delivery"


async def test_filesystem_append_counts_each_marker(tmp_path: Path) -> None:
    oracle = FilesystemOracle(tmp_path, marker="repeat-delivery")
    await oracle.reset()
    target = tmp_path / "note.txt"
    target.write_text("repeat-delivery", encoding="utf-8")
    with target.open("a", encoding="utf-8") as handle:
        handle.write("repeat-delivery")
    effects = await oracle.effects()
    assert len(effects) == 2
    await oracle.reset()
    assert await oracle.effects() == []


async def test_filesystem_reset_clears_extra_paths(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    index = tmp_path / "memory.db"
    notes.mkdir()
    index.write_text("stale-index", encoding="utf-8")
    oracle = FilesystemOracle(notes, marker="repeat-delivery", reset_paths=(index,))
    await oracle.reset()
    assert not index.exists()
    assert notes.exists()
