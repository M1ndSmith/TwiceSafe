"""Oracle protocol and effect records."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Effect:
    key: str
    data: dict[str, object]


class Oracle(Protocol):
    async def reset(self) -> None: ...

    async def effects(self) -> list[Effect]: ...
