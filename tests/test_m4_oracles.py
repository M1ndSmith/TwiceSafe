"""Filesystem, HTTP-log, and git oracle snapshots."""

from __future__ import annotations

import subprocess
from pathlib import Path
from urllib.request import Request, urlopen

from twicesafe.oracles.filesystem import FilesystemOracle
from twicesafe.oracles.git import GitOracle
from twicesafe.oracles.httplog import HttpLogOracle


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


async def test_httplog_oracle_counts_matching_requests() -> None:
    oracle = HttpLogOracle(marker="repeat-delivery")
    await oracle.reset()
    try:
        body = b'{"title":"repeat-delivery"}'
        for _ in range(2):
            request = Request(
                oracle.url,
                data=body,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=2) as response:
                assert response.status == 200
        effects = await oracle.effects()
        assert len(effects) == 2
        assert all(effect.data["marker"] == "repeat-delivery" for effect in effects)
        await oracle.reset()
        assert await oracle.effects() == []
    finally:
        await oracle.close()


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
