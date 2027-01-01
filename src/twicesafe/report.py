"""Aggregate trial results into JSON and terminal reports."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from twicesafe.scenarios import TrialResult
from twicesafe.stats import duplication_summary
from twicesafe.verdict import Verdict

SCHEMA_VERSION = 1
_VERDICT_NAMES = tuple(item.value for item in Verdict)


def build_report(*, adapter_path: str, trials: Sequence[TrialResult]) -> dict[str, Any]:
    grouped: dict[str, list[TrialResult]] = defaultdict(list)
    for trial in trials:
        grouped[trial.scenario].append(trial)
    scenarios: dict[str, Any] = {}
    for scenario, items in grouped.items():
        counts = {name: 0 for name in _VERDICT_NAMES}
        serialized: list[dict[str, Any]] = []
        claim = False
        for item in items:
            counts[item.verdict.value] += 1
            claim = claim or item.claim_violation
            row: dict[str, Any] = {
                "verdict": item.verdict.value,
                "claim_violation": item.claim_violation,
                "overlap_achieved": item.overlap_achieved,
                "effects": [{"key": effect.key, "data": effect.data} for effect in item.effects],
            }
            if item.verdict is Verdict.DUPLICATED:
                row["trace"] = item.trace
            serialized.append(row)
        summary = duplication_summary(duplicated=counts["DUPLICATED"], trials=len(items))
        scenarios[scenario] = {
            "trials_run": len(items),
            "counts": counts,
            "duplication_rate": summary.rate,
            "wilson_low": summary.low,
            "wilson_high": summary.high,
            "upper_bound_only": summary.upper_bound_only,
            "note": summary.note,
            "claim_violation": claim,
            "trials": serialized,
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "adapter": adapter_path,
        "scenarios": scenarios,
    }


def render_terminal(
    report: dict[str, Any],
    *,
    trials: Sequence[TrialResult] | None = None,
    tool: str | None = None,
) -> str:
    lines = _catch_summary(report, trials=trials, tool=tool)
    header = (
        "scenario  trials  SINGLE  REJECTED  DUPLICATED  MISSING  "
        "UNVERIFIABLE  HARNESS_ERROR  rate  Wilson  claim"
    )
    lines.append(header)
    scenarios = report.get("scenarios", {})
    if not isinstance(scenarios, dict):
        raise TypeError("report scenarios must be a mapping")
    notes: list[str] = []
    for scenario, raw in scenarios.items():
        if not isinstance(raw, dict):
            continue
        counts = raw.get("counts", {})
        if not isinstance(counts, dict):
            counts = {}
        low = float(raw.get("wilson_low", 0.0))
        high = float(raw.get("wilson_high", 0.0))
        rate = float(raw.get("duplication_rate", 0.0))
        claim = "yes" if raw.get("claim_violation") else "no"
        lines.append(
            f"{scenario}  {raw.get('trials_run', 0)}  "
            f"{counts.get('SINGLE', 0)}  {counts.get('REJECTED', 0)}  "
            f"{counts.get('DUPLICATED', 0)}  {counts.get('MISSING', 0)}  "
            f"{counts.get('UNVERIFIABLE', 0)}  {counts.get('HARNESS_ERROR', 0)}  "
            f"{rate:.4f}  [{low:.4f}, {high:.4f}]  {claim}"
        )
        note = raw.get("note")
        if isinstance(note, str):
            notes.append(f"{scenario}: {note}")
        if raw.get("upper_bound_only"):
            notes.append(
                f"{scenario}: 0 duplicates is an upper bound, not proof of safety."
            )
    lines.extend(notes)
    return "\n".join(lines) + "\n"


def _catch_summary(
    report: dict[str, Any],
    *,
    trials: Sequence[TrialResult] | None,
    tool: str | None,
) -> list[str]:
    if not trials:
        return []
    grouped: dict[str, list[TrialResult]] = defaultdict(list)
    for trial in trials:
        grouped[trial.scenario].append(trial)
    selected: list[str] = []
    for scenario, items in grouped.items():
        duplicated = any(item.verdict is Verdict.DUPLICATED for item in items)
        if scenario == "restart_retry" or scenario.startswith("restart_retry+") or duplicated:
            selected.append(scenario)
    if not selected:
        return []
    adapter = report.get("adapter", "")
    lines = [f"adapter: {adapter}"]
    if tool:
        lines.append(f"tool: {tool}")
    for scenario in selected:
        items = grouped[scenario]
        example = _example_trial(items)
        duplicated_count = sum(1 for item in items if item.verdict is Verdict.DUPLICATED)
        lines.append(f"scenario: {scenario}")
        if len(items) > 1:
            lines.append(f"duplicates: {duplicated_count} of {len(items)}")
        lines.append(f"calls delivered: {example.calls_delivered}")
        lines.append(f"effects observed: {len(example.effects)}")
        lines.append(f"verdict: {example.verdict.value}")
        claim = "yes" if example.claim_violation else "no"
        lines.append(f"claim violation: {claim}")
    lines.append("")
    return lines


def _example_trial(items: Sequence[TrialResult]) -> TrialResult:
    for item in items:
        if item.verdict is Verdict.DUPLICATED:
            return item
    return items[0]


def exit_code(trials: Sequence[TrialResult], *, strict: bool) -> int:
    if any(trial.verdict is Verdict.HARNESS_ERROR for trial in trials):
        return 2
    if any(trial.claim_violation for trial in trials):
        return 1
    if strict and any(trial.verdict is Verdict.DUPLICATED for trial in trials):
        return 1
    if any(trial.verdict is Verdict.UNVERIFIABLE for trial in trials):
        return 3
    return 0

