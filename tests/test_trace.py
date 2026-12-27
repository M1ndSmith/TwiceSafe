"""DUPLICATED trials carry a replayable trace without environment values."""

from __future__ import annotations

from pathlib import Path

from tests.helpers import make_adapter
from twicesafe.scenarios import run_trial
from twicesafe.verdict import Verdict


async def test_duplicated_lost_reply_includes_trace(tmp_path: Path) -> None:
    adapter = make_adapter("always_duplicates", tmp_path)
    result = await run_trial(adapter, "lost_reply")
    assert result.verdict is Verdict.DUPLICATED
    assert result.trace is not None
    assert result.trace["scenario"] == "lost_reply"
    assert result.trace["tool"] == "create_ticket"
    assert result.trace["arguments"] == {"title": "repeat-delivery"}
    request_ids = result.trace["request_ids"]
    assert isinstance(request_ids, list)
    assert len(request_ids) >= 2
    assert len(set(request_ids)) == len(request_ids)
    assert "env" not in result.trace
    dumped = str(result.trace)
    assert "TWICESAFE_DB" not in dumped


async def test_single_trial_may_omit_trace(tmp_path: Path) -> None:
    adapter = make_adapter("durable_unique", tmp_path)
    result = await run_trial(adapter, "baseline")
    assert result.verdict is Verdict.SINGLE
