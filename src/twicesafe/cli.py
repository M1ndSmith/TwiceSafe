"""Command-line interface for twicesafe."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from twicesafe.adapter import is_adapter_url, load_adapter
from twicesafe.driver import Driver
from twicesafe.report import build_report, exit_code, render_terminal
from twicesafe.scenarios import SCENARIOS, Adapter, TrialResult, run_trial

DEFAULT_TRIALS = 20


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2
    if args.command == "run":
        return _run(args)
    if args.command == "list-tools":
        return _list_tools(args)
    if args.command == "init":
        return _init(args)
    parser.print_help()
    return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="twicesafe")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run repeat-delivery scenarios against an adapter")
    run.add_argument("adapter", help="filesystem path to an executable Python adapter")
    run.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    run.add_argument("--json", dest="json_path", default=None)
    run.add_argument("--allow-side-effects", action="store_true")
    run.add_argument("--strict", action="store_true")

    listed = sub.add_parser("list-tools", help="list tools from a stdio or local HTTP MCP server")
    listed.add_argument("--url", dest="url", default=None, help="local Streamable HTTP endpoint")
    listed.add_argument("server_command", nargs=argparse.REMAINDER)

    init = sub.add_parser("init", help="write an adapter template")
    init.add_argument("name")
    return parser


def _run(args: argparse.Namespace) -> int:
    if not args.allow_side_effects:
        print(
            "run refuses to start without --allow-side-effects",
            file=sys.stderr,
        )
        return 2
    if args.trials < 1:
        print("--trials must be at least 1", file=sys.stderr)
        return 2
    adapter_arg = str(args.adapter)
    if is_adapter_url(adapter_arg):
        print("adapters must be a filesystem path, not a URL", file=sys.stderr)
        return 2
    adapter_path = Path(adapter_arg)
    if not adapter_path.is_file():
        print(f"adapter not found: {adapter_path}", file=sys.stderr)
        return 2
    try:
        trials = asyncio.run(_run_trials(adapter_path, args.trials))
    except Exception as exc:
        print(f"harness error: {exc}", file=sys.stderr)
        return 2
    report = build_report(adapter_path=str(adapter_path), trials=trials)
    with tempfile.TemporaryDirectory(prefix="twicesafe-") as tmp:
        tool = load_adapter(adapter_path, Path(tmp)).tool
    sys.stdout.write(render_terminal(report, trials=trials, tool=tool))
    if args.json_path is not None:
        Path(args.json_path).write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return exit_code(trials, strict=bool(args.strict))


async def _run_trials(adapter_path: Path, trials: int) -> list[TrialResult]:
    results: list[TrialResult] = []
    for _ in range(trials):
        for scenario in SCENARIOS:
            results.extend(await _run_scenario(adapter_path, scenario))
    return results


async def _run_scenario(adapter_path: Path, scenario: str) -> list[TrialResult]:
    results = [await _run_one(adapter_path, scenario, key=None)]
    with tempfile.TemporaryDirectory(prefix="twicesafe-") as tmp:
        adapter = load_adapter(adapter_path, Path(tmp))
        has_key = adapter.idempotency_key_arg is not None
    if has_key:
        results.append(
            await _run_one(adapter_path, scenario, key=f"twicesafe-{uuid4()}")
        )
    return results


async def _run_one(adapter_path: Path, scenario: str, *, key: str | None) -> TrialResult:
    with tempfile.TemporaryDirectory(prefix="twicesafe-") as tmp:
        adapter = load_adapter(adapter_path, Path(tmp))
        label = scenario
        if key is not None:
            adapter = _with_key(adapter, key)
            label = f"{scenario}+key"
        result = await run_trial(adapter, scenario)
        return _decorate(result, adapter_path=str(adapter_path), scenario=label)


def _with_key(adapter: Adapter, key: str) -> Adapter:
    if adapter.idempotency_key_arg is None:
        return adapter
    arguments = dict(adapter.arguments)
    arguments[adapter.idempotency_key_arg] = key
    return replace(adapter, arguments=arguments, key_honoured=True)


def _list_tools(args: argparse.Namespace) -> int:
    command = [str(part) for part in args.server_command]
    if command and command[0] == "--":
        command = command[1:]
    url = None if args.url is None else str(args.url)
    if url is None and not command:
        print("list-tools requires a server command after --", file=sys.stderr)
        return 2
    try:
        tools = asyncio.run(_list_tools_async(command, url=url))
    except Exception as exc:
        print(f"list-tools failed: {exc}", file=sys.stderr)
        return 2
    for name in tools:
        print(name)
    return 0


async def _list_tools_async(command: list[str], *, url: str | None = None) -> list[str]:
    async with Driver(command, {}, url=url) as driver:
        tools = await driver.list_tools()
    return [tool.name for tool in tools]


def _init(args: argparse.Namespace) -> int:
    name = str(args.name)
    if not name.isidentifier():
        print("init name must be a Python identifier", file=sys.stderr)
        return 2
    directory = Path("adapters")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.py"
    if path.exists():
        print(f"adapter already exists: {path}", file=sys.stderr)
        return 2
    path.write_text(_adapter_template(name), encoding="utf-8")
    print(path)
    return 0


def _adapter_template(name: str) -> str:
    return f'''"""Adapter template for {name}.

This file is executable Python. twicesafe loads it from a filesystem path and
calls load(work_dir). Never fetch an adapter from a URL.
"""

from __future__ import annotations

import sys
from pathlib import Path


def load(work_dir: Path) -> dict[str, object]:
    db_path = work_dir / "tickets.db"
    return {{
        "name": "{name}",
        "command": [sys.executable, "server.py"],
        "env": {{"TWICESAFE_DB": str(db_path)}},
        "tool": "create_ticket",
        "arguments": {{"title": "repeat-delivery"}},
        "db_path": db_path,
        "expected_title": "repeat-delivery",
        "expected_count": 1,
        "idempotent_hint": False,
    }}
'''


def _decorate(result: TrialResult, *, adapter_path: str, scenario: str) -> TrialResult:
    trace = result.trace
    if trace is not None:
        updated = dict(trace)
        updated["adapter"] = adapter_path
        updated["scenario"] = scenario
        trace = updated
    return replace(result, scenario=scenario, trace=trace)
