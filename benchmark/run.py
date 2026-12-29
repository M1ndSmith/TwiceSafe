"""Run the detection-accuracy benchmark and write raw JSON results."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BENCH = Path(__file__).resolve().parent
SRC = ROOT / "src"
SERVERS = ROOT / "fixtures" / "servers"
ADAPTERS = ROOT / "adapters"
COMP = BENCH / ".venv" / "bin"
RESULTS = BENCH / "results"
SEEDS = BENCH / "seeds"
TITLE = "repeat-delivery"
TIMEOUT = 600

sys.path.insert(0, str(BENCH))
sys.path.insert(0, str(SRC))

from count_effects import (  # noqa: E402
    count_tickets,
    count_title_groups,
    ground_truth,
)
from score import detection_score, map_report  # noqa: E402
from twicesafe.adapter import load_adapter  # noqa: E402
from twicesafe.scenarios import run_trial  # noqa: E402


@dataclass(frozen=True)
class Case:
    name: str
    script: str
    adapter: str
    key: str | None
    seed: str


CASES = (
    Case("always_duplicates", "always_duplicates.py", "always_duplicates.py", None, "tickets.sql"),
    Case("durable_unique", "durable_unique.py", "durable_unique.py", None, "tickets_unique.sql"),
    Case("memory_dedup", "memory_dedup.py", "memory_dedup.py", None, "tickets.sql"),
    Case("race_check_insert", "race_check_insert.py", "race_check_insert.py", None, "tickets.sql"),
    Case(
        "keyed_idempotent",
        "keyed_idempotent.py",
        "keyed_idempotent.py",
        None,
        "tickets_keyed.sql",
    ),
    Case(
        "keyed_idempotent_same_key",
        "keyed_idempotent.py",
        "keyed_idempotent.py",
        "same-key",
        "tickets_keyed.sql",
    ),
)

TOOLS = ("twicesafe", "oncecall", "mcp-rig", "safesink", "mcp-groundtruth")


def project_python() -> str:
    candidate = ROOT / ".venv" / "bin" / "python"
    if candidate.exists():
        return str(candidate)
    return sys.executable


def main() -> int:
    RESULTS.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for tool in TOOLS:
        for case in CASES:
            print(f"running {tool} {case.name}", flush=True)
            rows.append(run_one(tool, case))
    summary = {
        "schema_version": 1,
        "cases": [case.name for case in CASES],
        "tools": list(TOOLS),
        "rows": rows,
    }
    out = RESULTS / "summary.json"
    out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(out)
    return 0


def run_one(tool: str, case: Case) -> dict[str, Any]:
    work = Path(tempfile.mkdtemp(prefix=f"bench-{tool}-{case.name}-"))
    db_path = work / "tickets.db"
    native_path = RESULTS / f"{tool}-{case.name}.json"
    record: dict[str, Any] = {
        "tool": tool,
        "case": case.name,
        "delivery": delivery_name(tool),
        "db_path": str(db_path),
    }
    try:
        native = dispatch(tool, case, work, db_path)
        native_path.write_text(
            json.dumps(native, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        count = independent_count(tool, case, db_path, native)
        mapped = map_report(tool, native, case=case.name)
        truth = ground_truth(count)
        record.update(
            {
                "native_report": str(native_path.relative_to(ROOT)),
                "effect_count": count,
                "ground_truth": truth,
                "reported": mapped["reported"],
                "native_verdict": mapped["native"],
                "claim_violation": mapped["claim_violation"],
                "score": detection_score(truth, str(mapped["reported"])),
                "error": None,
            }
        )
    except Exception as exc:
        count = count_tickets(db_path)
        record.update(
            {
                "native_report": (
                    str(native_path.relative_to(ROOT)) if native_path.exists() else None
                ),
                "effect_count": count,
                "ground_truth": ground_truth(count),
                "reported": "inconclusive",
                "native_verdict": "error",
                "claim_violation": False,
                "score": "inconclusive",
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
    return record


def delivery_name(tool: str) -> str:
    names = {
        "twicesafe": "lost_reply",
        "oncecall": "lost_response_retry",
        "mcp-rig": "drop_response_retry",
        "safesink": "drop-result-after-response",
        "mcp-groundtruth": "once_vs_twice",
    }
    return names[tool]


def dispatch(tool: str, case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    if tool == "twicesafe":
        return run_twicesafe(case, work, db_path)
    if tool == "oncecall":
        return run_oncecall(case, work, db_path)
    if tool == "mcp-rig":
        return run_mcp_rig(case, work, db_path)
    if tool == "safesink":
        return run_safesink(case, work, db_path)
    if tool == "mcp-groundtruth":
        return run_mcpgt(case, work, db_path)
    raise ValueError(tool)


def run_twicesafe(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    return asyncio.run(_run_twicesafe(case, work, db_path))


async def _run_twicesafe(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    adapter = load_adapter(ADAPTERS / case.adapter, work)
    label = "lost_reply"
    if case.key is not None:
        arguments = dict(adapter.arguments)
        arguments["idempotency_key"] = case.key
        adapter = replace(adapter, arguments=arguments, key_honoured=True)
        label = "lost_reply+key"
    result = await run_trial(adapter, "lost_reply")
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
        "scenarios": {label: {"trials": [trial]}},
    }


def run_oncecall(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    config = work / "oncecall.toml"
    tagged = f"{TITLE}-{{tag}}"
    probe = f"{project_python()} {BENCH / 'count_probe.py'} {db_path} {tagged}"
    lines = [
        "[[tool]]",
        'name = "create_ticket"',
        f'arguments = {{ title = "{tagged}" }}',
    ]
    if case.key is not None:
        lines = [
            "[[tool]]",
            'name = "create_ticket"',
            f'arguments = {{ title = "{tagged}", idempotency_key = "{case.key}" }}',
            'key_argument = "idempotency_key"',
        ]
    lines += ["[tool.probe]", f"command = '''{probe}'''"]
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _copy_config(config, "oncecall", case.name)
    stdio = f"{project_python()} {BENCH / 'launch.py'} {db_path} {SERVERS / case.script}"
    proc = _run(
        [
            str(COMP / "oncecall"),
            "check",
            "--stdio",
            stdio,
            "--config",
            str(config),
            "--json",
        ]
    )
    payload = _json_or_text(proc)
    payload["_exit_code"] = proc.returncode
    payload["_stderr"] = proc.stderr
    payload["_config"] = str(config)
    return payload


def run_mcp_rig(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    suite = work / "suite.yaml"
    args = f"{{title: {TITLE}}}"
    if case.key is not None:
        args = f"{{title: {TITLE}, idempotency_key: {case.key}}}"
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
                "  - name: lost reply retry",
                "    call: create_ticket",
                f"    args: {args}",
                "    fault: drop_response",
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
    _copy_config(suite, "mcp-rig", case.name)
    junit = work / "junit.xml"
    proc = _run(
        [str(COMP / "mcp-rig"), "run", str(suite), "--junit", str(junit), "--server-logs"]
    )
    failures = _junit_failures(junit)
    observed = _mcp_rig_count(proc.returncode, failures, proc.stdout + "\n" + proc.stderr)
    if proc.returncode == 0:
        status = "passed"
    elif proc.returncode == 1:
        status = "failed"
    else:
        status = "error"
    return {
        "status": status,
        "exit_code": proc.returncode,
        "observed_count": observed,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "junit": junit.read_text(encoding="utf-8") if junit.exists() else "",
        "failures": failures,
    }


def run_safesink(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    seed = SEEDS / case.seed
    _run(
        [project_python(), str(BENCH / "init_db.py"), str(db_path), str(seed)],
        check=True,
    )
    arguments: dict[str, str] = {"title": TITLE}
    if case.key is not None:
        arguments["idempotency_key"] = case.key
    manifest = {
        "schemaVersion": "effectfence.mcp.v1",
        "server": {
            "transport": "stdio",
            "command": [project_python(), str(SERVERS / case.script)],
            "cwd": str(SERVERS),
            "env": {"TWICESAFE_DB": str(db_path), "PYTHONPATH": str(SRC)},
            "startupTimeoutSeconds": 15,
            "requestTimeoutSeconds": 30,
        },
        "observers": [
            {
                "id": "tickets",
                "kind": "sqlite-query",
                "database": str(db_path),
                "query": "SELECT id, title FROM tickets ORDER BY id",
            }
        ],
        "cases": [
            {
                "id": "create_ticket",
                "tool": "create_ticket",
                "arguments": arguments,
                "ambiguousResultFault": {
                    "mode": "drop-result-after-response",
                    "trials": 1,
                },
            }
        ],
    }
    manifest_path = work / "safesink.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _copy_config(manifest_path, "safesink", case.name)
    out = work / "safesink-report.json"
    proc = _run(
        [str(COMP / "safesink"), "mcp-verify", str(manifest_path), "--out", str(out), "--verbose"]
    )
    payload: dict[str, Any]
    if out.exists():
        loaded = json.loads(out.read_text(encoding="utf-8"))
        payload = loaded if isinstance(loaded, dict) else {"report": loaded}
    else:
        payload = _json_or_text(proc)
    payload["_exit_code"] = proc.returncode
    payload["_stdout"] = proc.stdout
    payload["_stderr"] = proc.stderr
    return payload


def run_mcpgt(case: Case, work: Path, db_path: Path) -> dict[str, Any]:
    fixture = work / "fixture"
    fixture.mkdir()
    arguments = '{ title = "repeat-delivery" }'
    if case.key is not None:
        arguments = '{ title = "repeat-delivery", idempotency_key = "same-key" }'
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
                *(
                    [
                        "mask = ["
                        '{ region = "records", column = "created_at", '
                        'kind = "timestamp" }]',
                    ]
                    if case.script == "keyed_idempotent.py"
                    else []
                ),
                "",
                "[[tools]]",
                'name = "create_ticket"',
                f"arguments = {arguments}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _copy_config(fixture / "fixture.toml", "mcp-groundtruth", case.name)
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
    twice_db = _mcpgt_twice_db(copies)
    if twice_db is not None:
        shutil.copy(twice_db, db_path)
        payload["_copied_db"] = str(db_path)
        payload["_twice_copy"] = str(twice_db)
    payload["_exit_code"] = proc.returncode
    payload["_stdout"] = proc.stdout
    payload["_stderr"] = proc.stderr
    payload["_copy_counts"] = [count_tickets(path) for path in sorted(copies.glob("*.db"))]
    return payload


def independent_count(
    tool: str,
    case: Case,
    db_path: Path,
    native: dict[str, Any],
) -> int:
    if tool == "oncecall":
        groups = count_title_groups(db_path)
        if not groups:
            return 0
        if case.key is not None:
            return groups[-1][1]
        return groups[0][1]
    if tool == "mcp-groundtruth":
        copied = native.get("_copied_db")
        if isinstance(copied, str):
            return count_tickets(Path(copied))
        return count_tickets(db_path)
    return count_tickets(db_path)


def _mcpgt_twice_db(copies: Path) -> Path | None:
    log_path = copies / "log.json"
    if not log_path.exists():
        return None
    loaded = json.loads(log_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, list):
        return None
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
    # control sessions write nothing; then once, twice, repeated three times.
    if len(episodes) >= 6:
        return episodes[5]
    twice = episodes[1::2]
    if twice:
        return twice[-1]
    return episodes[-1] if episodes else None


def _poll_mcpgt_db(copies: Path, stop: threading.Event) -> None:
    tmp = Path(tempfile.gettempdir())
    last_marker: tuple[int, float, str] | None = None
    index = 0
    log: list[dict[str, object]] = []
    while not stop.is_set():
        newest: Path | None = None
        newest_mtime = 0.0
        for path in tmp.glob("mcpgt-*/state/tickets.db"):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime >= newest_mtime:
                newest = path
                newest_mtime = mtime
        if newest is not None:
            try:
                stat = newest.stat()
                digest = hashlib.sha256(newest.read_bytes()).hexdigest()
            except OSError:
                digest = ""
                stat = None
            if digest and stat is not None:
                marker = (stat.st_ino, stat.st_mtime, digest)
                if marker != last_marker:
                    dest = copies / f"{index:04d}.db"
                    try:
                        shutil.copy(newest, dest)
                        log.append(
                            {
                                "file": dest.name,
                                "inode": stat.st_ino,
                                "count": count_tickets(dest),
                            }
                        )
                        (copies / "log.json").write_text(
                            json.dumps(log) + "\n",
                            encoding="utf-8",
                        )
                        last_marker = marker
                        index += 1
                    except OSError:
                        pass
        time.sleep(0.01)


def _latest_report(runs_dir: Path) -> Path | None:
    if not runs_dir.exists():
        return None
    reports = sorted(runs_dir.glob("*/report.json"))
    return reports[-1] if reports else None


def _mcp_rig_count(exit_code: int, failures: list[str], text: str) -> int | None:
    blob = "\n".join(failures) + "\n" + text
    match = re.search(r"json_path count: expected 1, got (\d+)", blob)
    if match:
        return int(match.group(1))
    if exit_code == 0:
        return 1
    return None


def _junit_failures(junit: Path) -> list[str]:
    if not junit.exists():
        return []
    root = ET.parse(junit).getroot()
    failures: list[str] = []
    for node in list(root.iter("failure")) + list(root.iter("error")):
        message = node.attrib.get("message", "")
        body = node.text or ""
        failures.append((message + "\n" + body).strip())
    return failures


def _json_or_text(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    text = proc.stdout.strip()
    if text:
        try:
            payload = json.loads(text)
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            pass
    return {"stdout": proc.stdout, "stderr": proc.stderr}


def _copy_config(path: Path, tool: str, case: str) -> None:
    dest_dir = RESULTS / "configs"
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix or ".txt"
    shutil.copy(path, dest_dir / f"{tool}-{case}{suffix}")


def _run(
    command: list[str],
    *,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    return subprocess.run(
        command,
        check=check,
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
        env=env,
        cwd=str(ROOT),
    )


if __name__ == "__main__":
    raise SystemExit(main())
