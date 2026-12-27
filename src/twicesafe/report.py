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


def render_terminal(report: dict[str, Any]) -> str:
    raise NotImplementedError("terminal report is not implemented")


def exit_code(trials: Sequence[TrialResult], *, strict: bool) -> int:
    raise NotImplementedError("exit codes are not implemented")
