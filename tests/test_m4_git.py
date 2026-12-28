"""Git oracle counts commits and branches."""

from __future__ import annotations

import subprocess
from pathlib import Path

from twicesafe.oracles.git import GitOracle


async def test_git_oracle_counts_commits_and_branches(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "twicesafe@example.invalid"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "twicesafe"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    (repo / "README").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "add", "README"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "seed"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    commits = GitOracle(repo, kind="commit", marker="repeat-delivery")
    branches = GitOracle(repo, kind="branch", marker="repeat-delivery")
    await commits.reset()
    (repo / "note.txt").write_text("repeat-delivery\n", encoding="utf-8")
    subprocess.run(["git", "add", "note.txt"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "repeat-delivery"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    assert len(await commits.effects()) == 1
    subprocess.run(
        ["git", "branch", "repeat-delivery"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    assert len(await branches.effects()) == 1
