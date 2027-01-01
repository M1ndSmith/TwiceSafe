"""GitHub Action runs the local fixture checks."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def test_ci_workflow_runs_ruff_mypy_and_pytest() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "uv sync --extra dev" in text
    assert "ruff check" in text
    assert "mypy --strict" in text
    assert "pytest" in text
    assert "docs/results.md" not in text
