# twicesafe

twicesafe checks whether an MCP server repeats a side effect when the same tool call is delivered more than once. It starts the server, sends one tool call under a scripted repeat pattern, and judges the outcome from oracle snapshots of real state.

![twicesafe checking memory_dedup](docs/demo.gif)

This GIF is a one-trial run of `memory_dedup`. Default `--trials` is 20.

## What a catch looks like

![twicesafe catching a restart duplicate on memory_dedup](docs/img/restart-duplicate.png)

```bash
uv run twicesafe run adapters/memory_dedup.py --trials 1 --allow-side-effects
```

A pass means no duplicate was seen in these trials, not proof of safety.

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

List tools on a local Streamable HTTP server that is already listening:

```bash
uv run twicesafe list-tools --url http://127.0.0.1:8000/mcp
```

`--url` accepts localhost only.

Write an adapter template:

```bash
uv run twicesafe init demo
```

That writes `adapters/demo.py`.

## Adapters

An adapter is executable Python. twicesafe loads the file from disk and calls `load(work_dir)`. It never fetches an adapter from a URL.

`load(work_dir)` returns the launch command, environment, tool name, arguments, expected count, and `idempotent_hint`. SQLite adapters also return `db_path` and `expected_title`. Other oracles set `oracle` to `filesystem`, `git`, or `httplog` and supply `oracle_config`. `expected_match` is the field map used to count effects. SQLite fixtures keep matching on `{title: ...}` through `expected_title`. If the adapter also declares `idempotency_key_arg`, each scenario runs twice: once without the key, and once with the same key on both deliveries. The stdio fixture adapters in `adapters/` declare no key.

The default transport is stdio. An HTTP adapter sets `transport` to `streamable-http`, a localhost `url`, and a `command` that starts the server. The HTTP fixture adapters listen on `127.0.0.1` only.

Public-server adapters also set `isolate` with a container image and a `network` allow-list. An empty list means `--network none`. The harness starts those servers with `docker run --rm -i`, mounts the trial work directory, and kills the named container on stop and on `restart_retry`. M1 fixtures stay uncontained local processes.

Each trial gets a fresh temporary work directory. Reports and traces omit environment values and credentials.

## What M1–M5 test

M1 ships four local SQLite fixture servers:

- `always_duplicates` inserts a new ticket on every call
- `memory_dedup` remembers titles in process memory and forgets them after a restart
- `durable_unique` keeps a unique title in SQLite across restarts
- `race_check_insert` checks for a title, then inserts, so overlapping calls can both write

M2 is the harness. On stdio it probes with `server/discover` and falls back to `initialize`. It runs six scenarios: `baseline`, `lost_reply`, `impatient_retry`, `cancel_then_retry`, `restart_retry`, and `concurrent`. A SQLite oracle counts ticket rows. Verdicts are observational: `SINGLE`, `REJECTED`, `DUPLICATED`, `MISSING`, `UNVERIFIABLE`, or `HARNESS_ERROR`. A claim violation is the extra statement that a duplicate contradicts `idempotentHint: true` or an adapter-declared honoured key.

M3 adds this CLI, a terminal table, and a JSON report with `schema_version: 1`. Each scenario reports verdict counts, the duplication rate, and a 95% Wilson interval. Every `DUPLICATED` trial includes a minimal replayable trace: adapter path, scenario, tool, arguments, request ids, delivery events, and observed effects.

M4 judges real local MCP servers from oracle snapshots. A filesystem oracle counts marker occurrences under a temp root, so overwrite of the same content is one effect and append of the same text twice is two effects. A git oracle counts commits or branches. An HTTP-log oracle counts matching requests to a local fake API. Public servers run in a container with no network unless the adapter lists what it needs. Survey results are in [`docs/results.md`](docs/results.md).

M5 adds Streamable HTTP, a GitHub Action, and an `@idempotent` decorator. HTTP fixtures reuse the four SQLite servers. `lost_reply` still discards the reply and resends with a new id. `restart_retry` still kills the server process, restarts it, and resends. `impatient_retry` still leaves the first call running. Cancel depends on era: handshake HTTP posts `notifications/cancelled`; modern HTTP aborts the in-flight POST. HTTP tests expect the same verdicts as the stdio table. Overlap that cannot be achieved stays `UNVERIFIABLE`.

`.github/workflows/ci.yml` runs `uv sync --extra dev`, `ruff check`, `mypy --strict`, and `pytest`. CI does not run the M4 public-server survey.

`@idempotent` stores results in SQLite under an atomic unique key. The same key and the same arguments replay the stored result. The same key and different arguments raise `IdempotencyConflict` and do not run the new arguments. After the TTL, the key is treated as new. A crash after the effect and before the record is committed can run the effect again on retry. That is at-least-once execution. The decorator does not provide exactly-once execution. `fixtures/servers/keyed_idempotent.py` uses the decorator. Without a key, repeats may duplicate. With the same key, repeats stay `SINGLE` unless that crash window produces a documented duplicate.

Exit codes, checked in this order:

- `2` usage error or any `HARNESS_ERROR`
- `1` any claim violation, or any `DUPLICATED` trial when `--strict` is set
- `3` any `UNVERIFIABLE` trial
- `0` otherwise

## What a pass does not prove

Zero duplicates in N trials is an upper bound from the Wilson interval. It is not proof of safety. A later trial, a slower machine, or a different overlap window can still produce a duplicate. A public-server pass is still that upper bound. An HTTP pass is still that upper bound.

## Closest existing tool

`mcp-fault` is a stdio JSON-RPC proxy. It records a trace and infers a duplicate side effect when the same tool and argument hash ran upstream again after a lost or failed reply. It does not open a database or otherwise inspect server state.

twicesafe is the client. It delivers the repeat itself and judges the result from oracle snapshots of real state. A second identical call is an observation. Whether that observation contradicts a server claim is a separate statement.

A detection-accuracy comparison against oncecall, mcp-rig, SafeSink, and mcp-groundtruth is in [`docs/benchmark.md`](docs/benchmark.md). Restart and overlap coverage is in [`docs/benchmark-coverage.md`](docs/benchmark-coverage.md). Those runs are not part of CI.
