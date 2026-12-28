"""Filesystem oracle that counts marker occurrences in files under a root."""

from __future__ import annotations

from pathlib import Path

from twicesafe.oracle import Effect


class FilesystemOracle:
    def __init__(self, root: Path, marker: str) -> None:
        self._root = root
        self._marker = marker

    async def reset(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        for path in sorted(self._root.rglob("*"), reverse=True):
            if path.is_file() or path.is_symlink():
                path.unlink()
            elif path.is_dir():
                path.rmdir()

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
