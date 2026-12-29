"""Run the restart and overlap coverage benchmark and write raw JSON results."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
SRC = ROOT / "src"
SERVERS = ROOT / "fixtures" / "servers"
ADAPTERS = ROOT / "adapters"
COMP = BENCH / ".venv" / "bin"
RESULTS = BENCH / "results" / "coverage"
SEEDS = BENCH / "seeds"
TITLE = "repeat-delivery"
TIMEOUT = 600
OVERLAP_TRIALS = 20

sys.path.insert(0, str(BENCH))
sys.path.insert(0, str(SRC))

from count_effects import count_tickets, count_title_groups, ground_truth  # noqa: E402
from run import (  # noqa: E402
    CASES,
    Case,
    _json_or_text,
    _junit_failures,
    _latest_report,
    _mcp_rig_count,
    _poll_mcpgt_db,
    _run,
    project_python,
)
from score import coverage_label, detection_score, map_report  # noqa: E402
from twicesafe.adapter import load_adapter  # noqa: E402
from twicesafe.scenarios import run_trial  # noqa: E402

RESTART_CASES = tuple(
    case
    for case in CASES
    if case.name in {"memory_dedup", "durable_unique", "always_duplicates"}
)
CASE_BY_NAME = {case.name: case for case in CASES}
TOOLS = ("twicesafe", "oncecall", "mcp-rig", "safesink", "mcp-groundtruth")


def main() -> int:
    if RESULTS.exists():
        for path in RESULTS.rglob("*"):
            if path.is_file() and path.name != ".gitkeep":
                path.unlink()
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "configs").mkdir(parents=True, exist_ok=True)
    restart_rows: list[dict[str, Any]] = []
    overlap_rows: list[dict[str, Any]] = []
    oncecall_http_error: str | None = None

    for case in RESTART_CASES:
        for tool in TOOLS:
            print(f"restart {tool} {case.name}", flush=True)
            restart_rows.append(run_restart(tool, case))

    race = CASE_BY_NAME["race_check_insert"]
    memory = CASE_BY_NAME["memory_dedup"]
    for trial in range(OVERLAP_TRIALS):
        print(f"overlap twicesafe concurrent race {trial}", flush=True)
        overlap_rows.append(run_twicesafe_overlap(race, "concurrent", trial))
        print(f"overlap twicesafe impatient_retry race {trial}", flush=True)
        overlap_rows.append(run_twicesafe_overlap(race, "impatient_retry", trial))
        print(f"overlap twicesafe concurrent memory_dedup {trial}", flush=True)
        overlap_rows.append(run_twicesafe_overlap(memory, "concurrent", trial))
        print(f"overlap twicesafe impatient_retry memory_dedup {trial}", flush=True)
        overlap_rows.append(run_twicesafe_overlap(memory, "impatient_retry", trial))

    for trial in range(OVERLAP_TRIALS):
        print(f"overlap oncecall late_commit race {trial}", flush=True)
        row, oncecall_http_error = run_oncecall_overlap(race, trial, oncecall_http_error)
        overlap_rows.append(row)

    overlap_rows.extend(untestable_overlap_rows())
    print("overlap mcp-groundtruth race_check_insert", flush=True)
    overlap_rows.extend(run_mcpgt_overlap(race))
    print("overlap mcp-groundtruth memory_dedup", flush=True)
    overlap_rows.extend(run_mcpgt_overlap(memory))

    summary = {
        "schema_version": 1,
        "overlap_trials": OVERLAP_TRIALS,
        "restart": restart_rows,
        "overlap": overlap_rows,
        "overlap_summary": summarize_overlap(overlap_rows),
        "oncecall_http_error": oncecall_http_error,
    }
    out = RESULTS / "summary.json"
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(out)
    return 0


def run_restart(tool: str, case: Case) -> dict[str, Any]:
    if tool == "twicesafe":
        return run_twicesafe_case(case, "restart_retry", suite="restart", trial=0)
    if tool == "mcp-rig":
        return run_mcp_rig_restart(case)
    reasons = {
        "oncecall": "stdio check is a same-process retry and cannot restart",
        "safesink": "retry and drop-result-after-response stay in one process",
        "mcp-groundtruth": "sequential once-vs-twice stays in one process",
    }
    return untestable_row(
        tool,
        case.name,
        delivery=restart_delivery(tool),
        suite="restart",
        trial=0,
        reason=reasons[tool],
    )


def restart_delivery(tool: str) -> str:
    names = {
        "twicesafe": "restart_retry",
        "oncecall": "stdio_same_process_retry",
        "mcp-rig": "disconnect_retry",
        "safesink": "same_process_retry",
        "mcp-groundtruth": "once_vs_twice",
    }
    return names[tool]


def run_twicesafe_overlap(case: Case, scenario: str, trial: int) -> dict[str, Any]:
    return run_twicesafe_case(case, scenario, suite="overlap", trial=trial)


def run_twicesafe_case(
    case: Case,
    scenario: str,
    *,
    suite: str,
    trial: int,
) -> dict[str, Any]:
    work = Path(tempfile.mkdtemp(prefix=f"cov-{suite}-twicesafe-{case.name}-{scenario}-"))
    db_path = work / "tickets.db"
    native_path = native_file(f"twicesafe-{case.name}-{scenario}-{trial:02d}.json")
    record = base_record(
        "twicesafe",
        case.name,
        scenario,
        suite=suite,
        trial=trial,
        db_path=db_path,
    )
    try:
        native = asyncio.run(_run_twicesafe(case, work, db_path, scenario))
        write_json(native_path, native)
        count = count_tickets(db_path)
        mapped = map_report("twicesafe", native, case=case.name, scenario=scenario)
        fill_scored(record, native_path, count, mapped)
    except Exception as exc:
        fill_error(record, native_path, db_path, exc)
    return record


async def _run_twicesafe(
    case: Case,
    work: Path,
    db_path: Path,
    scenario: str,
) -> dict[str, Any]:
    adapter = load_adapter(ADAPTERS / case.adapter, work)
    result = await run_trial(adapter, scenario)
    trial = {
        "verdict": result.verdict.value,
        "claim_violation": result.claim_violation,
        "overlap_achieved": result.overlap_achieved,
        "effects": [{"key": effect.key, "data": effect.data} for effect in result.effects],
    }
    return {
        "schema_version": 1,
        "adapter": str(ADAPTERS / case.adapter),
        "db_path": str(db_path),
        "scenarios": {scenario: {"trials": [trial]}},
    }


def run_mcp_rig_restart(case: Case) -> dict[str, Any]:
    work = Path(tempfile.mkdtemp(prefix=f"cov-restart-mcp-rig-{case.name}-"))
    db_path = work / "tickets.db"
    native_path = native_file(f"mcp-rig-{case.name}-disconnect_retry.json")
    record = base_record(
        "mcp-rig",
        case.name,
        "disconnect_retry",
        suite="restart",
        trial=0,
        db_path=db_path,
    )
    try:
        native = _run_mcp_rig_disconnect(case, work, db_path)
        write_json(native_path, native)
        count = count_tickets(db_path)
        mapped = map_report("mcp-rig", native, case=case.name)
        fill_scored(record, native_path, count, mapped)
        record["process_restarted"] = native.get("process_restarted")
        record["pids_seen"] = native.get("pids_seen")
    except Exception as exc:
        fill_error(record, native_path, db_path, exc)
    return record


def _run_mcp_rig_disconnect(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    suite = work / "suite.yaml"
    path_env = os.environ.get("PATH", "")
    suite.write_text(
        "\n".join(
            [
                "server:",
                f"  command: {project_python()}",
                "  args:",
                f"    - {SERVERS / case.script}",
                "  env:",
                f"    TWICESAFE_DB: {db_path}",
                f"    PYTHONPATH: {SRC}",
                f"    PATH: {path_env}",
                "tests:",
                "  - name: disconnect retry",
                "    call: create_ticket",
                f"    args: {{title: {TITLE}}}",
                "    fault: disconnect",
                "    timeout_s: 5",
                "    retry:",
                "      attempts: 1",
                "    verify:",
                "      - call: list_tickets",
                "        expect:",
                "          json_path: {count: 1}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    copy_config(suite, f"mcp-rig-{case.name}-disconnect_retry.yaml")
    junit = work / "junit.xml"
    seen: list[int] = []
    stop = threading.Event()
    poller = threading.Thread(
        target=_poll_script_pids,
        args=(SERVERS / case.script, seen, stop),
        daemon=True,
    )
    poller.start()
    try:
        proc = _run(
            [str(COMP / "mcp-rig"), "run", str(suite), "--junit", str(junit), "--server-logs"]
        )
    finally:
        stop.set()
        poller.join(timeout=2)
    failures = _junit_failures(junit)
    observed = _mcp_rig_count(proc.returncode, failures, proc.stdout + "\n" + proc.stderr)
    if proc.returncode == 0:
        status = "passed"
    elif proc.returncode == 1:
        status = "failed"
    else:
        status = "error"
    unique = sorted(set(seen))
    return {
        "status": status,
        "exit_code": proc.returncode,
        "observed_count": observed,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "junit": junit.read_text(encoding="utf-8") if junit.exists() else "",
        "failures": failures,
        "pids_seen": unique,
        "process_restarted": _process_restarted(seen),
    }


def run_oncecall_overlap(
    case: Case,
    trial: int,
    prior_error: str | None,
) -> tuple[dict[str, Any], str | None]:
    if prior_error is not None:
        return (
            untestable_row(
                "oncecall",
                case.name,
                delivery="late_commit",
                suite="overlap",
                trial=trial,
                reason=prior_error,
            ),
            prior_error,
        )
    work = Path(tempfile.mkdtemp(prefix=f"cov-overlap-oncecall-{case.name}-"))
    db_path = work / "tickets.db"
    native_path = native_file(f"oncecall-{case.name}-late_commit-{trial:02d}.json")
    record = base_record(
        "oncecall",
        case.name,
        "late_commit",
        suite="overlap",
        trial=trial,
        db_path=db_path,
    )
    try:
        native = _run_oncecall_http(case, work, db_path, trial)
        write_json(native_path, native)
        if not _oncecall_http_observed(native, db_path):
            reason = (
                "localhost HTTP late_commit could not observe SQLite: "
                + str(native.get("_stderr") or native.get("error") or native)
            )
            write_json(
                native_path,
                {"untestable": True, "reason": reason, "native": native},
            )
            return (
                untestable_row(
                    "oncecall",
                    case.name,
                    delivery="late_commit",
                    suite="overlap",
                    trial=trial,
                    reason=reason,
                    native_path=native_path,
                ),
                reason,
            )
        count = _oncecall_late_commit_count(db_path)
        mapped = map_report("oncecall", native, case=case.name, scenario="late_commit")
        fill_scored(record, native_path, count, mapped)
        return record, None
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        write_json(native_path, {"untestable": True, "reason": reason})
        return (
            untestable_row(
                "oncecall",
                case.name,
                delivery="late_commit",
                suite="overlap",
                trial=trial,
                reason=reason,
                native_path=native_path,
            ),
            reason,
        )


def _run_oncecall_http(case: Case, work: Path, db_path: Path, trial: int) -> dict[str, Any]:
    port = _free_port()
    config = work / "oncecall.toml"
    tagged = f"{TITLE}-{{tag}}"
    probe = f"{project_python()} {BENCH / 'count_probe.py'} {db_path} {tagged}"
    config.write_text(
        "\n".join(
            [
                "[[tool]]",
                'name = "create_ticket"',
                f'arguments = {{ title = "{tagged}" }}',
                "[tool.probe]",
                f"command = '''{probe}'''",
                "",
            ]
        ),
        encoding="utf-8",
    )
    copy_config(config, f"oncecall-{case.name}-late_commit-{trial:02d}.toml")
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["TWICESAFE_DB"] = str(db_path)
    env["TWICESAFE_TRANSPORT"] = "streamable-http"
    env["TWICESAFE_PORT"] = str(port)
    server = subprocess.Popen(
        [project_python(), str(SERVERS / case.script)],
        cwd=str(SERVERS),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_port(port, server)
        proc = _run(
            [
                str(COMP / "oncecall"),
                "check",
                "--url",
                f"http://127.0.0.1:{port}/mcp",
                "--config",
                str(config),
                "--fault",
                "late_commit",
                "--json",
            ]
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)
    payload = _json_or_text(proc)
    payload["_exit_code"] = proc.returncode
    payload["_stderr"] = proc.stderr
    payload["_config"] = str(config)
    payload["_url"] = f"http://127.0.0.1:{port}/mcp"
    if server.stderr is not None:
        payload["_server_stderr"] = server.stderr.read()
    return payload


def _oncecall_http_observed(native: dict[str, Any], db_path: Path) -> bool:
    rows = native.get("reports")
    if not isinstance(rows, list) or not rows:
        return False
    row = rows[0]
    if not isinstance(row, dict):
        return False
    faults = row.get("fault_rounds")
    if not isinstance(faults, dict):
        return False
    verdict = str(faults.get("late_commit", ""))
    return verdict in {"safe", "repeats"} and db_path.exists()


def _oncecall_late_commit_count(db_path: Path) -> int:
    groups = count_title_groups(db_path)
    if not groups:
        return 0
    return groups[-1][1]


def untestable_overlap_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    reasons = {
        ("oncecall", "memory_dedup"): "oncecall has no two-process delivery",
        ("mcp-rig", "race_check_insert"): "mcp-rig has no concurrent two-call case",
        ("mcp-rig", "memory_dedup"): "mcp-rig has no concurrent two-call case",
        ("safesink", "race_check_insert"): "SafeSink retry stays in one process",
        ("safesink", "memory_dedup"): "SafeSink retry stays in one process",
    }
    deliveries = {
        "oncecall": "no_two_process",
        "mcp-rig": "no_concurrent_case",
        "safesink": "same_process_retry",
    }
    for (tool, case), reason in reasons.items():
        rows.append(
            untestable_row(
                tool,
                case,
                delivery=deliveries[tool],
                suite="overlap",
                trial=None,
                reason=reason,
            )
        )
    return rows


def run_mcpgt_overlap(case: Case) -> list[dict[str, Any]]:
    work = Path(tempfile.mkdtemp(prefix=f"cov-overlap-mcpgt-{case.name}-"))
    db_path = work / "tickets.db"
    native_path = native_file(f"mcp-groundtruth-{case.name}-concurrent.json")
    try:
        native = _run_mcpgt_concurrent(case, work, db_path)
        write_json(native_path, native)
    except Exception as exc:
        write_json(native_path, {"error": f"{type(exc).__name__}: {exc}"})
        rows = []
        for mode in ("single_connection", "two_process"):
            for trial in range(OVERLAP_TRIALS):
                record = base_record(
                    "mcp-groundtruth",
                    case.name,
                    mode,
                    suite="overlap",
                    trial=trial,
                    db_path=db_path,
                )
                fill_error(record, native_path, db_path, exc)
                rows.append(record)
        return rows
    copies = work / "copies"
    episodes = _mcpgt_episodes(copies)
    concurrent_eps = episodes[6:] if len(episodes) >= 6 else episodes
    rows = []
    offset = 0
    for mode in ("single_connection", "two_process"):
        attempts = _mcpgt_mode_attempts(native, mode)
        mode_eps = concurrent_eps[offset : offset + max(len(attempts), OVERLAP_TRIALS)]
        if not attempts:
            rows.append(
                untestable_row(
                    "mcp-groundtruth",
                    case.name,
                    delivery=mode,
                    suite="overlap",
                    trial=None,
                    reason=_mcpgt_skip_reason(native, mode),
                    native_path=native_path,
                )
            )
            continue
        for trial, attempt in enumerate(attempts):
            record = base_record(
                "mcp-groundtruth",
                case.name,
                mode,
                suite="overlap",
                trial=trial,
                db_path=db_path,
            )
            mapped = map_report(
                "mcp-groundtruth",
                native,
                case=case.name,
                scenario=mode,
                attempt=trial,
            )
            if trial < len(mode_eps):
                count = count_tickets(mode_eps[trial])
                record["copied_db"] = str(mode_eps[trial])
            else:
                count = 0
            fill_scored(record, native_path, count, mapped)
            record["attempt_label"] = attempt.get("label")
            rows.append(record)
        offset += len(attempts)
    return rows


def _run_mcpgt_concurrent(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    fixture = work / "fixture"
    fixture.mkdir()
    shutil.copy(SEEDS / case.seed, fixture / case.seed)
    (fixture / "fixture.toml").write_text(
        "\n".join(
            [
                "[fixture]",
                f'name = "{case.name}"',
                f'command = ["{project_python()}", "{SERVERS / case.script}"]',
                "",
                "[fixture.env]",
                'TWICESAFE_DB = "{state}/tickets.db"',
                f'PYTHONPATH = "{SRC}"',
                "",
                "[state]",
                'locations = ["sqlite:tickets.db"]',
                "",
                "[[adapters]]",
                'kind = "sqlite"',
                'label = "tickets.db"',
                f'seed = "{case.seed}"',
                'business = ["tickets"]',
                "",
                "[[tools]]",
                'name = "create_ticket"',
                'arguments = { title = "repeat-delivery" }',
                "",
            ]
        ),
        encoding="utf-8",
    )
    copy_config(fixture / "fixture.toml", f"mcp-groundtruth-{case.name}-concurrent.toml")
    runs_dir = work / "mcpgt-runs"
    copies = work / "copies"
    copies.mkdir()
    stop = threading.Event()
    poller = threading.Thread(
        target=_poll_mcpgt_db,
        args=(copies, stop),
        daemon=True,
    )
    poller.start()
    try:
        proc = _run(
            [
                str(COMP / "mcpgt"),
                "run",
                str(fixture),
                "--tool",
                "create_ticket",
                "--runs",
                "3",
                "--concurrent-attempts",
                str(OVERLAP_TRIALS),
                "--runs-dir",
                str(runs_dir),
            ]
        )
    finally:
        stop.set()
        poller.join(timeout=2)
    report_path = _latest_report(runs_dir)
    if report_path is not None:
        loaded = json.loads(report_path.read_text(encoding="utf-8"))
        payload = loaded if isinstance(loaded, dict) else {"report": loaded}
    else:
        payload = _json_or_text(proc)
    payload["_exit_code"] = proc.returncode
    payload["_stdout"] = proc.stdout
    payload["_stderr"] = proc.stderr
    payload["_episode_counts"] = [count_tickets(path) for path in _mcpgt_episodes(copies)]
    payload["_copy_counts"] = [count_tickets(path) for path in sorted(copies.glob("*.db"))]
    payload["_db_path"] = str(db_path)
    return payload


def _mcpgt_episodes(copies: Path) -> list[Path]:
    log_path = copies / "log.json"
    if not log_path.exists():
        return []
    loaded = json.loads(log_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, list):
        return []
    episodes: list[Path] = []
    current: Path | None = None
    current_inode: int | None = None
    for item in loaded:
        if not isinstance(item, dict):
            continue
        path = copies / str(item.get("file", ""))
        count = int(item.get("count", 0))
        inode = int(item.get("inode", 0))
        if count == 0:
            if current is not None:
                episodes.append(current)
                current = None
                current_inode = None
            continue
        if current is not None and current_inode is not None and inode != current_inode:
            episodes.append(current)
        current = path
        current_inode = inode
    if current is not None:
        episodes.append(current)
    return episodes


def _mcpgt_mode_attempts(native: dict[str, Any], mode: str) -> list[dict[str, Any]]:
    tools = native.get("tools")
    if not isinstance(tools, list):
        return []
    for tool in tools:
        if not isinstance(tool, dict) or tool.get("tool") != "create_ticket":
            continue
        verdicts = tool.get("verdicts")
        if not isinstance(verdicts, list):
            return []
        for item in verdicts:
            if not isinstance(item, dict) or item.get("test") != "concurrent_idempotence":
                continue
            concurrency = item.get("concurrency")
            if not isinstance(concurrency, dict):
                return []
            attempts = concurrency.get("attempts")
            if not isinstance(attempts, list):
                return []
            return [
                attempt
                for attempt in attempts
                if isinstance(attempt, dict) and attempt.get("mode") == mode
            ]
    return []


def _mcpgt_skip_reason(native: dict[str, Any], mode: str) -> str:
    tools = native.get("tools")
    if isinstance(tools, list):
        for tool in tools:
            if isinstance(tool, dict) and tool.get("tool") == "create_ticket":
                note = tool.get("concurrent_note")
                if isinstance(note, str) and note:
                    return note
    return f"mcp-groundtruth produced no {mode} attempts"


def summarize_overlap(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row["tool"]), str(row["case"]), str(row["delivery"]))
        groups.setdefault(key, []).append(row)
    summary: list[dict[str, Any]] = []
    for (tool, case, delivery), items in groups.items():
        if all(item.get("coverage") == "untestable" for item in items):
            summary.append(
                {
                    "tool": tool,
                    "case": case,
                    "delivery": delivery,
                    "trials": 0,
                    "count_gt_1": 0,
                    "reported_of_those": 0,
                    "false_alarms": 0,
                    "coverage": "untestable",
                    "reason": items[0].get("error"),
                }
            )
            continue
        duplicated = [item for item in items if item.get("ground_truth") == "duplicated"]
        reported = [item for item in duplicated if item.get("reported") == "duplicate"]
        false_alarms = [item for item in items if item.get("coverage") == "false_alarm"]
        summary.append(
            {
                "tool": tool,
                "case": case,
                "delivery": delivery,
                "trials": len(items),
                "count_gt_1": len(duplicated),
                "reported_of_those": len(reported),
                "false_alarms": len(false_alarms),
                "found": sum(1 for item in items if item.get("coverage") == "found"),
                "missed": sum(1 for item in items if item.get("coverage") == "missed"),
                "no_duplicate_to_find": sum(
                    1 for item in items if item.get("coverage") == "no_duplicate_to_find"
                ),
                "inconclusive": sum(1 for item in items if item.get("coverage") == "inconclusive"),
            }
        )
    return summary


def untestable_row(
    tool: str,
    case: str,
    *,
    delivery: str,
    suite: str,
    trial: int | None,
    reason: str,
    native_path: Path | None = None,
) -> dict[str, Any]:
    path = native_path or native_file(f"{tool}-{case}-{delivery}-untestable.json")
    if native_path is None:
        write_json(path, {"untestable": True, "reason": reason})
    return {
        "tool": tool,
        "case": case,
        "suite": suite,
        "delivery": delivery,
        "trial": trial,
        "db_path": None,
        "native_report": str(path.relative_to(ROOT)),
        "effect_count": None,
        "ground_truth": None,
        "reported": None,
        "native_verdict": "untestable",
        "claim_violation": False,
        "score": "untestable",
        "coverage": coverage_label("missing", "inconclusive", untestable=True),
        "error": reason,
        "process_restarted": None,
    }


def base_record(
    tool: str,
    case: str,
    delivery: str,
    *,
    suite: str,
    trial: int,
    db_path: Path,
) -> dict[str, Any]:
    return {
        "tool": tool,
        "case": case,
        "suite": suite,
        "delivery": delivery,
        "trial": trial,
        "db_path": str(db_path),
        "process_restarted": None,
    }


def fill_scored(
    record: dict[str, Any],
    native_path: Path,
    count: int,
    mapped: dict[str, Any],
) -> None:
    truth = ground_truth(count)
    reported = str(mapped["reported"])
    record.update(
        {
            "native_report": str(native_path.relative_to(ROOT)),
            "effect_count": count,
            "ground_truth": truth,
            "reported": reported,
            "native_verdict": mapped["native"],
            "claim_violation": mapped["claim_violation"],
            "score": detection_score(truth, reported),
            "coverage": coverage_label(truth, reported),
            "error": None,
        }
    )


def fill_error(
    record: dict[str, Any],
    native_path: Path,
    db_path: Path,
    exc: Exception,
) -> None:
    count = count_tickets(db_path)
    truth = ground_truth(count)
    record.update(
        {
            "native_report": (
                str(native_path.relative_to(ROOT)) if native_path.exists() else None
            ),
            "effect_count": count,
            "ground_truth": truth,
            "reported": "inconclusive",
            "native_verdict": "error",
            "claim_violation": False,
            "score": "inconclusive",
            "coverage": coverage_label(truth, "inconclusive"),
            "error": f"{type(exc).__name__}: {exc}",
        }
    )


def native_file(name: str) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    return RESULTS / name


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def copy_config(path: Path, name: str) -> None:
    dest_dir = RESULTS / "configs"
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(path, dest_dir / name)


def _poll_script_pids(script: Path, seen: list[int], stop: threading.Event) -> None:
    target = str(script)
    while not stop.is_set():
        for pid in _pids_for_script(target):
            seen.append(pid)
        time.sleep(0.01)


def _pids_for_script(target: str) -> set[int]:
    found: set[int] = set()
    proc = Path("/proc")
    if not proc.exists():
        return found
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmd = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode()
        except OSError:
            continue
        if target in cmd:
            found.add(int(entry.name))
    return found


def _process_restarted(seen: list[int]) -> bool:
    ordered: list[int] = []
    for pid in seen:
        if not ordered or ordered[-1] != pid:
            ordered.append(pid)
    unique_in_order = []
    for pid in ordered:
        if pid not in unique_in_order:
            unique_in_order.append(pid)
        elif unique_in_order[-1] != pid:
            return True
    return len(set(seen)) > 1


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_port(port: int, server: subprocess.Popen[str]) -> None:
    deadline = time.time() + 10
    while time.time() < deadline:
        if server.poll() is not None:
            err = ""
            if server.stderr is not None:
                err = server.stderr.read()
            raise RuntimeError(f"HTTP fixture exited before listen: {err}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"HTTP fixture did not listen on port {port}")


if __name__ == "__main__":
    raise SystemExit(main())
