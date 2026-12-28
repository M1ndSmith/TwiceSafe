"""Adapter for mcp-server-git git_create_branch."""

from __future__ import annotations

from pathlib import Path

IMAGE = "twicesafe-m4:local"
VERSION = "2026.12.25"
MARKER = "repeat-delivery"


def load(work_dir: Path) -> dict[str, object]:
    repo = work_dir / "repo"
    return {
        "name": "git_create_branch",
        "command": ["mcp-server-git", "--repository", str(repo)],
        "env": {
            "GIT_AUTHOR_NAME": "twicesafe",
            "GIT_AUTHOR_EMAIL": "twicesafe@example.invalid",
            "GIT_COMMITTER_NAME": "twicesafe",
            "GIT_COMMITTER_EMAIL": "twicesafe@example.invalid",
        },
        "tool": "git_create_branch",
        "arguments": {"repo_path": str(repo), "branch_name": MARKER},
        "oracle": "git",
        "oracle_config": {"repo": str(repo), "kind": "branch", "marker": MARKER},
        "expected_match": {"marker": MARKER, "kind": "branch"},
        "expected_count": 1,
        "idempotent_hint": False,
        "work_dir": str(work_dir),
        "isolate": {"image": IMAGE, "network": []},
        "package": f"mcp-server-git=={VERSION}",
    }
