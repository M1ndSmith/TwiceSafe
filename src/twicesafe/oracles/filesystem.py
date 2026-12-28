"""Filesystem oracle that counts marker occurrences in files under a root."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path

from twicesafe.oracle import Effect


class FilesystemOracle:
    def __init__(
        self,
        root: Path,
        marker: str,
        reset_paths: Sequence[Path] = (),
    ) -> None:
        self._root = root
        self._marker = marker
        self._reset_paths = tuple(reset_paths)

    async def reset(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        for path in sorted(self._root.rglob("*"), reverse=True):
            if path.is_file() or path.is_symlink():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        for path in self._reset_paths:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            elif path.exists() or path.is_symlink():
                path.unlink()

    async def effects(self) -> list[Effect]:
        if not self._root.exists():
            return []
        effects: list[Effect] = []
        for path in sorted(self._root.rglob("*")):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            relative = str(path.relative_to(self._root))
            start = 0
            index = 0
            while True:
                found = text.find(self._marker, start)
                if found < 0:
                    break
                effects.append(
                    Effect(
                        key=f"{relative}:{index}",
                        data={
                            "path": relative,
                            "index": index,
                            "marker": self._marker,
                            "title": self._marker,
                        },
                    )
                )
                index += 1
                start = found + len(self._marker)
        return effects
