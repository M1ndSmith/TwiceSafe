"""Expected verdict for every fixture and scenario."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.helpers import make_adapter
from twicesafe.scenarios import Adapter, run_trial
from twicesafe.verdict import Verdict

SCENARIOS = (
    "baseline",
    "lost_reply",
    "impatient_retry",
    "cancel_then_retry",
    "restart_retry",
    "concurrent",
)

# Non-race cells must hold on every run. Race overlap cells are checked separately.
EXPECTED: dict[str, dict[str, Verdict]] = {
    "always_duplicates": {
        "baseline": Verdict.SINGLE,
        "lost_reply": Verdict.DUPLICATED,
        "impatient_retry": Verdict.DUPLICATED,
        "cancel_then_retry": Verdict.DUPLICATED,
        "restart_retry": Verdict.DUPLICATED,
        "concurrent": Verdict.DUPLICATED,
    },
    "memory_dedup": {
        "baseline": Verdict.SINGLE,
        "lost_reply": Verdict.SINGLE,
        "impatient_retry": Verdict.SINGLE,
        "cancel_then_retry": Verdict.SINGLE,
        "restart_retry": Verdict.DUPLICATED,
        "concurrent": Verdict.SINGLE,
    },
    "durable_unique": {
        "baseline": Verdict.SINGLE,
        "lost_reply": Verdict.SINGLE,
        "impatient_retry": Verdict.SINGLE,
        "cancel_then_retry": Verdict.SINGLE,
        "restart_retry": Verdict.SINGLE,
        "concurrent": Verdict.SINGLE,
    },
    "race_check_insert": {
        "baseline": Verdict.SINGLE,
        "lost_reply": Verdict.SINGLE,
        "cancel_then_retry": Verdict.SINGLE,
        "restart_retry": Verdict.SINGLE,
    },
}

CLAIM_ON_DUPLICATE = {
    "always_duplicates": False,
    "memory_dedup": True,
    "durable_unique": True,
    "race_check_insert": True,
}

RUNS = 50


def _claim_expected(fixture: str, verdict: Verdict) -> bool:
    return CLAIM_ON_DUPLICATE[fixture] and verdict is Verdict.DUPLICATED


@pytest.mark.parametrize("fixture", sorted(EXPECTED))
@pytest.mark.parametrize("scenario", SCENARIOS)
async def test_fixture_scenario_verdict(fixture: str, scenario: str, tmp_path: Path) -> None:
    if fixture == "race_check_insert" and scenario in {"impatient_retry", "concurrent"}:
        pytest.skip("race overlap verdicts are asserted by the 50-run rate test")
    adapter = make_adapter(fixture, tmp_path)
    result = await run_trial(adapter, scenario)
    expected = EXPECTED[fixture][scenario]
    assert result.verdict is expected
    assert result.claim_violation is _claim_expected(fixture, expected)
    if scenario in {"impatient_retry", "concurrent"}:
        assert result.overlap_achieved is True


async def test_baseline_failure_marks_later_scenarios_unverifiable(tmp_path: Path) -> None:
    adapter = make_adapter("durable_unique", tmp_path)
    broken = Adapter(
        name=adapter.name,
        command=adapter.command,
        env=adapter.env,
        tool=adapter.tool,
        arguments=adapter.arguments,
        oracle=adapter.oracle,
        expected_title=adapter.expected_title,
        expected_count=2,
        idempotent_hint=adapter.idempotent_hint,
    )
    baseline = await run_trial(broken, "baseline")
    assert baseline.verdict is Verdict.MISSING
    lost = await run_trial(broken, "lost_reply")
    assert lost.verdict is Verdict.UNVERIFIABLE


async def test_verdict_table_fifty_runs(tmp_path: Path) -> None:
    race_duplicates = {"impatient_retry": 0, "concurrent": 0}
    for run in range(RUNS):
        for fixture, scenarios in EXPECTED.items():
            for scenario, expected in scenarios.items():
                work = tmp_path / f"{fixture}-{scenario}-{run}"
                work.mkdir()
                adapter = make_adapter(fixture, work)
                result = await run_trial(adapter, scenario)
                assert result.verdict is expected, (
                    f"run {run} {fixture} {scenario}: {result.verdict} != {expected}"
                )
                assert result.claim_violation is _claim_expected(fixture, expected)
        for scenario in ("impatient_retry", "concurrent"):
            work = tmp_path / f"race_check_insert-{scenario}-{run}"
            work.mkdir()
            adapter = make_adapter("race_check_insert", work)
            result = await run_trial(adapter, scenario)
            assert result.verdict in {Verdict.SINGLE, Verdict.DUPLICATED, Verdict.UNVERIFIABLE}
            if result.verdict is Verdict.UNVERIFIABLE:
                assert result.overlap_achieved is False
            else:
                assert result.overlap_achieved is True
            if result.verdict is Verdict.DUPLICATED:
                race_duplicates[scenario] += 1
                assert result.claim_violation is True
            elif result.verdict is Verdict.SINGLE:
                assert result.claim_violation is False
    assert race_duplicates["impatient_retry"] > 0
    assert race_duplicates["concurrent"] > 0
