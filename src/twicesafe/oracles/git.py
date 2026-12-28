"""Git oracle that counts commits or branches in a temporary repository."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Literal

from twicesafe.oracle import Effect

GitKind = Literal["commit", "branch"]


class GitOracle:
    def __init__(self, repo: Path, *, kind: GitKind, marker: str) -> None:
        if kind not in {"commit", "branch"}:
            raise ValueError("git oracle kind must be commit or branch")
        self._repo = repo
        self._kind = kind
        self._marker = marker

    async def reset(self) -> None:
        if self._repo.exists():
            shutil.rmtree(self._repo)
        self._repo.mkdir(parents=True, exist_ok=True)
        self._git("init")
        self._git("config", "user.email", "twicesafe@example.invalid")
        self._git("config", "user.name", "twicesafe")
        self._git("commit", "--allow-empty", "-m", "twicesafe-seed")

    async def effects(self) -> list[Effect]:
        if not (self._repo / ".git").exists():
            return []
        if self._kind == "commit":
            return self._commit_effects()
        return self._branch_effects()

    def _commit_effects(self) -> list[Effect]:
        output = self._git("log", "--format=%H%x00%s")
        effects: list[Effect] = []
        for line in output.splitlines():
            if "\x00" not in line:
                continue
            commit_hash, subject = line.split("\x00", 1)
            if self._marker not in subject:
                continue
            effects.append(
                Effect(
                    key=commit_hash,
                    data={
                        "kind": "commit",
                        "marker": self._marker,
                        "title": self._marker,
                        "subject": subject,
                    },
                )
            )
        return effects

    def _branch_effects(self) -> list[Effect]:
        output = self._git("branch", "--format=%(refname:short)")
        effects: list[Effect] = []
        for name in output.splitlines():
            branch = name.strip()
            if self._marker not in branch:
                continue
            effects.append(
                Effect(
                    key=f"branch:{branch}",
                    data={
                        "kind": "branch",
                        "marker": self._marker,
                        "title": self._marker,
                        "name": branch,
                    },
                )
            )
        return effects

    def _git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=self._repo,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout
