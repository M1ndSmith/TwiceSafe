"""Local HTTP-writing fixture is judged by the HTTP-log oracle."""

from __future__ import annotations

from pathlib import Path

from twicesafe.adapter import load_adapter
from twicesafe.scenarios import run_trial
from twicesafe.verdict import Verdict

ROOT = Path(__file__).resolve().parents[1]


async def test_http_fixture_lost_reply_duplicates(tmp_path: Path) -> None:
    adapter = load_adapter(ROOT / "adapters" / "http_always_duplicates.py", tmp_path)
    baseline = await run_trial(adapter, "baseline")
    assert baseline.verdict is Verdict.SINGLE
    lost = await run_trial(adapter, "lost_reply")
    assert lost.verdict is Verdict.DUPLICATED
