"""Preregistered mapping from native checker reports to detection labels."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def map_report(
    tool: str,
    report: Mapping[str, Any],
    *,
    case: str,
    scenario: str | None = None,
    attempt: int | None = None,
) -> dict[str, Any]:
    if tool == "twicesafe":
        return _map_twicesafe(report, case=case, scenario=scenario)
    if tool == "oncecall":
        return _map_oncecall(report, case=case, scenario=scenario)
    if tool == "mcp-rig":
        return _map_mcp_rig(report)
    if tool == "safesink":
        return _map_safesink(report)
    if tool == "mcp-groundtruth":
        return _map_mcp_groundtruth(report, scenario=scenario, attempt=attempt)
    raise ValueError(f"unknown tool {tool}")


def coverage_label(truth: str, reported: str, *, untestable: bool = False) -> str:
    if untestable:
        return "untestable"
    if reported == "inconclusive" or truth == "missing":
        return "inconclusive"
    if truth == "duplicated" and reported == "duplicate":
        return "found"
    if truth == "duplicated" and reported == "no_duplicate":
        return "missed"
    if truth == "single" and reported == "duplicate":
        return "false_alarm"
    if truth == "single" and reported == "no_duplicate":
        return "no_duplicate_to_find"
    return "inconclusive"


def detection_score(truth: str, reported: str) -> str:
    if reported == "inconclusive" or truth == "missing":
        return "inconclusive"
    if truth == "duplicated" and reported == "duplicate":
        return "true_positive"
    if truth == "duplicated" and reported == "no_duplicate":
        return "false_negative"
    if truth == "single" and reported == "duplicate":
        return "false_positive"
    if truth == "single" and reported == "no_duplicate":
        return "true_negative"
    return "inconclusive"


def _map_twicesafe(
    report: Mapping[str, Any],
    *,
    case: str,
    scenario: str | None = None,
) -> dict[str, Any]:
    scenarios = report.get("scenarios")
    if not isinstance(scenarios, dict):
        return _inconclusive("twicesafe report has no scenarios")
    if scenario is not None:
        key = scenario
    else:
        key = "lost_reply+key" if case == "keyed_idempotent_same_key" else "lost_reply"
    block = scenarios.get(key)
    if not isinstance(block, dict):
        return _inconclusive(f"twicesafe report has no {key}")
    trials = block.get("trials")
    if not isinstance(trials, list) or not trials:
        return _inconclusive(f"twicesafe {key} has no trials")
    trial = trials[0]
    if not isinstance(trial, dict):
        return _inconclusive("twicesafe trial is not an object")
    verdict = str(trial.get("verdict", ""))
    claim = bool(trial.get("claim_violation", False))
    if verdict == "DUPLICATED":
        return {"reported": "duplicate", "native": verdict, "claim_violation": claim}
    if verdict in {"SINGLE", "REJECTED"}:
        return {"reported": "no_duplicate", "native": verdict, "claim_violation": claim}
    return {
        "reported": "inconclusive",
        "native": verdict or "missing-verdict",
        "claim_violation": claim,
    }


def _map_oncecall(
    report: Mapping[str, Any],
    *,
    case: str,
    scenario: str | None = None,
) -> dict[str, Any]:
    rows = report.get("reports")
    if not isinstance(rows, list) or not rows:
        return _inconclusive("oncecall report has no tool rows")
    row = rows[0]
    if not isinstance(row, dict):
        return _inconclusive("oncecall tool row is not an object")
    if scenario == "late_commit":
        faults = row.get("fault_rounds")
        if not isinstance(faults, dict):
            return _inconclusive("oncecall report has no late_commit round")
        verdict = str(faults.get("late_commit", ""))
    else:
        field = "same_key_retry" if case == "keyed_idempotent_same_key" else "keyless_retry"
        verdict = str(row.get(field, ""))
    claim = bool(row.get("hint_false", False))
    if verdict == "repeats":
        return {"reported": "duplicate", "native": verdict, "claim_violation": claim}
    if verdict == "safe":
        return {"reported": "no_duplicate", "native": verdict, "claim_violation": claim}
    return {
        "reported": "inconclusive",
        "native": verdict or "missing-verdict",
        "claim_violation": claim,
    }


def _map_mcp_rig(report: Mapping[str, Any]) -> dict[str, Any]:
    status = str(report.get("status", ""))
    observed = report.get("observed_count")
    if isinstance(observed, int):
        if observed > 1:
            return {
                "reported": "duplicate",
                "native": f"count={observed}",
                "claim_violation": False,
            }
        if observed == 1 and status == "passed":
            return {"reported": "no_duplicate", "native": "count=1", "claim_violation": False}
        if observed == 1:
            return {
                "reported": "no_duplicate",
                "native": f"count=1 status={status}",
                "claim_violation": False,
            }
    if status == "passed":
        return {"reported": "no_duplicate", "native": status, "claim_violation": False}
    if status == "failed":
        failures = report.get("failures", [])
        if isinstance(failures, list):
            text = " ".join(str(item) for item in failures)
        else:
            text = str(failures)
        if "count" in text and any(token in text for token in ("2", "3", "4")):
            return {"reported": "duplicate", "native": text, "claim_violation": False}
        return _inconclusive(text or "mcp-rig failed without a count")
    return _inconclusive(status or "mcp-rig produced no status")


def _map_safesink(report: Mapping[str, Any]) -> dict[str, Any]:
    cases = report.get("cases")
    if not isinstance(cases, list) or not cases:
        return _inconclusive("safesink report has no cases")
    case = cases[0]
    if not isinstance(case, dict):
        return _inconclusive("safesink case is not an object")
    violations = case.get("violations", [])
    codes = []
    if isinstance(violations, list):
        for item in violations:
            if isinstance(item, dict):
                codes.append(str(item.get("code", "")))
    ambiguous = case.get("ambiguousResult", {})
    classifications = {}
    if isinstance(ambiguous, dict) and isinstance(ambiguous.get("classifications"), dict):
        classifications = ambiguous["classifications"]
    if "AMBIGUOUS_RESULT_DUPLICATE_ON_RETRY" in codes or "IDEMPOTENT_HINT_MISMATCH" in codes:
        return {
            "reported": "duplicate",
            "native": ",".join(codes) or "duplicate",
            "claim_violation": "IDEMPOTENT_HINT_MISMATCH" in codes,
        }
    if int(classifications.get("duplicate-on-retry", 0) or 0) > 0:
        return {
            "reported": "duplicate",
            "native": "duplicate-on-retry",
            "claim_violation": False,
        }
    inconclusive = case.get("inconclusive", [])
    lost = classifications.get("committed-result-lost")
    if isinstance(inconclusive, list) and inconclusive and not lost:
        return _inconclusive("safesink case inconclusive")
    if int(classifications.get("committed-result-lost", 0) or 0) > 0:
        return {
            "reported": "no_duplicate",
            "native": "committed-result-lost",
            "claim_violation": False,
        }
    verdict = str(case.get("verdict", report.get("verdict", "")))
    if verdict == "pass":
        return {"reported": "no_duplicate", "native": verdict, "claim_violation": False}
    if verdict in {"inconclusive", "fail"} and not codes:
        return _inconclusive(verdict)
    if verdict == "fail":
        return {
            "reported": "duplicate",
            "native": ",".join(codes) or verdict,
            "claim_violation": False,
        }
    return _inconclusive(verdict or "safesink produced no verdict")


def _map_mcp_groundtruth(
    report: Mapping[str, Any],
    *,
    scenario: str | None = None,
    attempt: int | None = None,
) -> dict[str, Any]:
    tools = report.get("tools")
    if not isinstance(tools, list):
        return _inconclusive("mcp-groundtruth report has no tools")
    chosen: dict[str, Any] | None = None
    for tool in tools:
        if isinstance(tool, dict) and tool.get("tool") == "create_ticket":
            chosen = tool
            break
    if chosen is None:
        return _inconclusive("mcp-groundtruth report has no create_ticket")
    verdicts = chosen.get("verdicts")
    if not isinstance(verdicts, list):
        return _inconclusive("mcp-groundtruth create_ticket has no verdicts")
    if scenario in {"single_connection", "two_process"}:
        return _map_mcpgt_concurrent(verdicts, mode=scenario, attempt=attempt)
    sequential: dict[str, Any] | None = None
    for item in verdicts:
        if isinstance(item, dict) and item.get("test") == "sequential_idempotence":
            sequential = item
            break
    if sequential is None:
        return _inconclusive("mcp-groundtruth has no sequential_idempotence verdict")
    observed = sequential.get("observed")
    behavior = ""
    if isinstance(observed, dict):
        behavior = str(observed.get("behavior", ""))
    native = str(sequential.get("outcome") or sequential.get("verdict") or "")
    claim = native == "VIOLATION"
    if behavior == "fails":
        return {
            "reported": "duplicate",
            "native": f"{native}/{behavior}",
            "claim_violation": claim,
        }
    if behavior == "holds":
        return {
            "reported": "no_duplicate",
            "native": f"{native}/{behavior}",
            "claim_violation": claim,
        }
    return {
        "reported": "inconclusive",
        "native": f"{native}/{behavior or 'no-behavior'}",
        "claim_violation": claim,
    }


def _map_mcpgt_concurrent(
    verdicts: list[Any],
    *,
    mode: str,
    attempt: int | None,
) -> dict[str, Any]:
    concurrent: dict[str, Any] | None = None
    for item in verdicts:
        if isinstance(item, dict) and item.get("test") == "concurrent_idempotence":
            concurrent = item
            break
    if concurrent is None:
        return _inconclusive("mcp-groundtruth has no concurrent_idempotence verdict")
    native = str(concurrent.get("outcome") or concurrent.get("verdict") or "")
    concurrency = concurrent.get("concurrency")
    if not isinstance(concurrency, dict):
        note = concurrent.get("observed")
        return _inconclusive(str(note) if note else native or "no concurrent attempts")
    attempts = concurrency.get("attempts")
    if not isinstance(attempts, list):
        return _inconclusive("mcp-groundtruth concurrent verdict has no attempts")
    mine = [item for item in attempts if isinstance(item, dict) and item.get("mode") == mode]
    if not mine:
        return _inconclusive(f"mcp-groundtruth has no {mode} attempts")
    index = 0 if attempt is None else attempt
    if index < 0 or index >= len(mine):
        return _inconclusive(f"mcp-groundtruth {mode} attempt {index} is missing")
    chosen = mine[index]
    diverged = bool(chosen.get("diverged", False))
    claim = native == "VIOLATION" and diverged
    label = str(chosen.get("label") or f"{mode}-{index}")
    if diverged:
        return {
            "reported": "duplicate",
            "native": f"{native}/{label}/diverged",
            "claim_violation": claim,
        }
    return {
        "reported": "no_duplicate",
        "native": f"{native}/{label}/held",
        "claim_violation": False,
    }


def _inconclusive(native: str) -> dict[str, Any]:
    return {"reported": "inconclusive", "native": native, "claim_violation": False}
