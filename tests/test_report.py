"""Versioned JSON reports, terminal tables, and exit codes."""

from __future__ import annotations

from twicesafe.oracle import Effect
from twicesafe.report import SCHEMA_VERSION, build_report, exit_code, render_terminal
from twicesafe.scenarios import TrialResult
from twicesafe.verdict import Verdict


def _trial(
    scenario: str,
    verdict: Verdict,
    *,
    claim_violation: bool = False,
    trace: dict[str, object] | None = None,
    effects: list[Effect] | None = None,
    calls_delivered: int = 0,
) -> TrialResult:
    return TrialResult(
        scenario=scenario,
        verdict=verdict,
        claim_violation=claim_violation,
        effects=effects
        or [Effect(key="1:repeat-delivery", data={"id": 1, "title": "repeat-delivery"})],
        overlap_achieved=None,
        trace=trace,
        calls_delivered=calls_delivered,
    )


def test_json_report_uses_schema_version_1() -> None:
    report = build_report(
        adapter_path="adapters/always_duplicates.py",
        trials=[
            _trial("baseline", Verdict.SINGLE),
            _trial(
                "lost_reply",
                Verdict.DUPLICATED,
                trace={
                    "adapter": "adapters/always_duplicates.py",
                    "scenario": "lost_reply",
                    "tool": "create_ticket",
                    "arguments": {"title": "repeat-delivery"},
                    "request_ids": [3, 4],
                    "events": ["tools/call", "discard", "tools/call"],
                    "effects": [{"key": "1:repeat-delivery"}, {"key": "2:repeat-delivery"}],
                },
            ),
        ],
    )
    assert report["schema_version"] == SCHEMA_VERSION == 1
    assert "scenarios" in report
    lost = report["scenarios"]["lost_reply"]
    assert lost["counts"]["DUPLICATED"] == 1
    assert lost["trials"][0]["trace"]["request_ids"] == [3, 4]
    dumped = str(report)
    assert "TWICESAFE_DB" not in dumped
    assert "env" not in lost["trials"][0]["trace"]
    assert "calls_delivered" not in dumped
    assert set(report) == {"schema_version", "adapter", "scenarios"}


def test_terminal_table_includes_wilson_and_upper_bound() -> None:
    report = build_report(
        adapter_path="adapters/durable_unique.py",
        trials=[_trial("baseline", Verdict.SINGLE), _trial("lost_reply", Verdict.SINGLE)],
    )
    text = render_terminal(report)
    assert "baseline" in text
    assert "lost_reply" in text
    assert "Wilson" in text or "wilson" in text.lower()
    assert "upper bound" in text.lower()
    assert "not proof of safety" in text.lower()


def test_terminal_restart_summary_shows_duplicate_catch() -> None:
    trials = [
        _trial(
            "restart_retry",
            Verdict.DUPLICATED,
            claim_violation=True,
            calls_delivered=2,
            effects=[
                Effect(key="1:repeat-delivery", data={"id": 1, "title": "repeat-delivery"}),
                Effect(key="2:repeat-delivery", data={"id": 2, "title": "repeat-delivery"}),
            ],
        )
    ]
    report = build_report(adapter_path="adapters/memory_dedup.py", trials=trials)
    text = render_terminal(report, trials=trials, tool="create_ticket")
    assert "adapter: adapters/memory_dedup.py" in text
    assert "tool: create_ticket" in text
    assert "scenario: restart_retry" in text
    assert "calls delivered: 2" in text
    assert "effects observed: 2" in text
    assert "verdict: DUPLICATED" in text
    assert "claim violation: yes" in text
    assert "calls_delivered" not in str(report)


def test_terminal_restart_summary_shows_pass() -> None:
    trials = [
        _trial("restart_retry", Verdict.SINGLE, calls_delivered=2),
    ]
    report = build_report(adapter_path="adapters/durable_unique.py", trials=trials)
    text = render_terminal(report, trials=trials, tool="create_ticket")
    assert "adapter: adapters/durable_unique.py" in text
    assert "tool: create_ticket" in text
    assert "scenario: restart_retry" in text
    assert "calls delivered: 2" in text
    assert "effects observed: 1" in text
    assert "verdict: SINGLE" in text
    assert "claim violation: no" in text


def test_exit_code_order() -> None:
    assert exit_code([_trial("baseline", Verdict.SINGLE)], strict=False) == 0
    assert (
        exit_code(
            [_trial("lost_reply", Verdict.DUPLICATED, claim_violation=True)],
            strict=False,
        )
        == 1
    )
    assert exit_code([_trial("lost_reply", Verdict.DUPLICATED)], strict=True) == 1
    assert exit_code([_trial("lost_reply", Verdict.DUPLICATED)], strict=False) == 0
    assert exit_code([_trial("concurrent", Verdict.UNVERIFIABLE)], strict=False) == 3
    assert exit_code([_trial("baseline", Verdict.HARNESS_ERROR)], strict=False) == 2
    mixed = [
        _trial("baseline", Verdict.HARNESS_ERROR),
        _trial("lost_reply", Verdict.DUPLICATED, claim_violation=True),
        _trial("concurrent", Verdict.UNVERIFIABLE),
    ]
    assert exit_code(mixed, strict=True) == 2
