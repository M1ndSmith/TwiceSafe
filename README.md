# twicesafe

twicesafe checks whether an MCP server repeats a side effect when the same tool call is delivered more than once. It starts the server, sends one tool call under a scripted repeat pattern, and judges the outcome from oracle snapshots of real state.

## Run the CLI

Install the project, then run an adapter from a filesystem path:

```bash
uv sync
uv run twicesafe run adapters/durable_unique.py --trials 20 --json out.json --allow-side-effects
```

`run` refuses to start without `--allow-side-effects`, because the scenarios call tools that write. Default `--trials` is 20. `--strict` exits 1 if any trial is `DUPLICATED`, even when that duplicate does not contradict a server claim.

List tools on a stdio server:

```bash
uv run twicesafe list-tools -- python fixtures/servers/durable_unique.py
```

Write an adapter template:

```bash
uv run twicesafe init demo
```

That writes `adapters/demo.py`.

## Adapters

An adapter is executable Python. twicesafe loads the file from disk and calls `load(work_dir)`. It never fetches an adapter from a URL.

`load(work_dir)` returns the launch command, environment, tool name, arguments, database path, expected title and count, and `idempotent_hint`. If the adapter also declares `idempotency_key_arg`, each scenario runs twice: once without the key, and once with the same key on both deliveries. The fixture adapters in `adapters/` declare no key.

Each trial gets a fresh temporary work directory. Reports and traces omit environment values and credentials.

## What M1–M3 test

M1 ships four local SQLite fixture servers:

- `always_duplicates` inserts a new ticket on every call
- `memory_dedup` remembers titles in process memory and forgets them after a restart
- `durable_unique` keeps a unique title in SQLite across restarts
- `race_check_insert` checks for a title, then inserts, so overlapping calls can both write

M2 is the harness. On stdio it probes with `server/discover` and falls back to `initialize`. It runs six scenarios: `baseline`, `lost_reply`, `impatient_retry`, `cancel_then_retry`, `restart_retry`, and `concurrent`. A SQLite oracle counts ticket rows. Verdicts are observational: `SINGLE`, `REJECTED`, `DUPLICATED`, `MISSING`, `UNVERIFIABLE`, or `HARNESS_ERROR`. A claim violation is the extra statement that a duplicate contradicts `idempotentHint: true` or an adapter-declared honoured key.

M3 adds this CLI, a terminal table, and a JSON report with `schema_version: 1`. Each scenario reports verdict counts, the duplication rate, and a 95% Wilson interval. Every `DUPLICATED` trial includes a minimal replayable trace: adapter path, scenario, tool, arguments, request ids, delivery events, and observed effects.

Exit codes, checked in this order:

- `2` usage error or any `HARNESS_ERROR`
- `1` any claim violation, or any `DUPLICATED` trial when `--strict` is set
- `3` any `UNVERIFIABLE` trial
- `0` otherwise

## What a pass does not prove

Zero duplicates in N trials is an upper bound from the Wilson interval. It is not proof of safety. A later trial, a slower machine, or a different overlap window can still produce a duplicate. M3 runs local fixture adapters only. Filesystem and HTTP oracles, public servers, and container isolation are later work.

## Closest existing tool

`mcp-fault` is a stdio JSON-RPC proxy. It records a trace and infers a duplicate side effect when the same tool and argument hash ran upstream again after a lost or failed reply. It does not open a database or otherwise inspect server state.

twicesafe is the client. It delivers the repeat itself and judges the result from oracle snapshots of real state. A second identical call is an observation. Whether that observation contradicts a server claim is a separate statement.
