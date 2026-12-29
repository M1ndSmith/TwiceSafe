# Restart and overlap coverage benchmark

This note preregisters the mapping used to score restart and overlap coverage. The result tables below are from the recorded run on 29 December 2026.

## Question

Did each tool run a delivery that can expose a restart or overlap duplicate, and did it report that duplicate when an independent count from the same run was greater than 1?

The sequential detection run in [`benchmark.md`](benchmark.md) asked a different question: after each checker ran its own same-process retry, did the report match the independent count? That run found no accuracy gap. This run measures coverage of deliveries the sequential retry never injects.

Two metrics stay separate:

- Coverage: did the tool run a delivery that can expose this bug, and did it report the duplicate when the independent count was greater than 1?
- Detection: when the tool did run that delivery, did its report match the independent count from the same run?

If a tool has no supported way to inject the delivery, the row is `untestable`. Competitors are not patched. Scores are not changed to make any tool win. If another tool finds a duplicate twicesafe misses, the table says so.

## Systems under test

Local SQLite fixtures. Title `repeat-delivery`. Fresh temporary directory per trial. No API keys.

Restart cases, one trial each, deterministic:

- `memory_dedup`: same-process retry stays at 1 row. After a process restart, the retry writes a second row. `idempotentHint: true`, so a found duplicate is also a claim contradiction.
- `durable_unique`: restart retry should stay at 1 row. Control against false duplicate reports.
- `always_duplicates`: restart retry should leave 2 rows.

Overlap cases, repeated because a race can miss:

- `race_check_insert`: sequential retry usually stays at 1. Overlapping calls can leave 2. Run 20 trials.
- `memory_dedup` under two processes: each process has an empty in-memory set, so two concurrent processes can both insert. twicesafe `concurrent` stays in one process and is expected to stay at 1. mcp-groundtruth `two_process` may find this duplicate. That outcome is reported even if it favors another tool. Run 20 trials.

Cancel-then-retry stays out of this round. None of the four competitors exposes a cancel-then-retry delivery, so every competitor row would be `untestable` and the table would not measure detection.

`list_tickets` is a read-only fixture tool so mcp-rig can verify state. twicesafe still judges from its SQLite oracle.

## Checkers and pinned versions

Competitors install into `benchmark/.venv` so their MCP SDK pins cannot disturb twicesafe's `mcp==2.4.1`.

- twicesafe: this repo
- oncecall-mcp `0.1.0`
- mcp-rig `0.4.1`
- safesink `0.4.3`
- mcp-groundtruth `0.7.0`

## Closest native delivery per tool

Each tool uses the closest delivery it already supports.

Restart:

- twicesafe: `restart_retry`. Keep the trial work dir, then count the DB. Score the named scenario from the report.
- oncecall `0.1.0`: stdio `check` is a same-process retry and cannot restart. Restart is `untestable`.
- mcp-rig `0.4.1`: `fault: drop_response` stays same-process. `fault: disconnect` ends the connection; a retry reconnects and may start a new server process. Use `disconnect` plus one retry as the closest restart-like delivery, and record whether the process actually restarted.
- SafeSink `0.4.3`: retry and `drop-result-after-response` stay in one process. Restart is `untestable`.
- mcp-groundtruth `0.7.0`: sequential once-vs-twice is same-process. Restart is `untestable`.

Overlap:

- twicesafe: `concurrent` and `impatient_retry`. Keep the trial work dir, then count the DB. Score the named scenario from the report. On `memory_dedup`, both stay in one process.
- oncecall `0.1.0`: `--fault` works only with `--url`. Overlap on the current stdio fixtures is `untestable` unless a localhost HTTP fixture is started and oncecall is pointed at it with `--fault late_commit`. If that HTTP path cannot observe SQLite, keep `untestable`. oncecall has no two-process delivery, so the `memory_dedup` two-process case is `untestable` for oncecall.
- mcp-rig `0.4.1`: no concurrent two-call case. Overlap is `untestable`.
- SafeSink `0.4.3`: overlap is `untestable`.
- mcp-groundtruth `0.7.0`: concurrent idempotence is supported for `idempotentHint: true`. Score `single_connection` and `two_process` separately. Count the concurrent-session database, not the earlier sequential twice session.

## Independent ground truth

A counter, separate from every checker's verdict code, opens the trial database after the checker exits and counts matching ticket rows. This is the same counter as [`benchmark/count_effects.py`](../benchmark/count_effects.py).

- `duplicated`: count > 1
- `single`: count == 1
- `missing`: count == 0

mcp-groundtruth deletes its temporary state directory when the process exits. The runner copies `tickets.db` while the run is in progress. After the sequential once and twice sessions, later populated copies are the concurrent-session databases, in `single_connection` order and then `two_process` order.

oncecall rewrites the title with a per-round tag. The independent count for a `late_commit` trial matches that round's title group.

## Coverage labels

Preregistered before the run:

- `found`: count > 1 and the tool reported a duplicate
- `missed`: count > 1 and the tool reported no duplicate
- `untestable`: the tool cannot inject that delivery
- `no_duplicate_to_find`: count == 1
- `false_alarm`: count == 1 and the tool reported a duplicate
- `inconclusive`: the tool ran, but the report or the independent count could not be judged

## Detection labels

When the tool ran the delivery, detection uses the existing mapping in [`benchmark/score.py`](../benchmark/score.py): true positive, false negative, false positive, true negative, or inconclusive.

Reported duplicate:

- twicesafe `DUPLICATED` on the named scenario
- oncecall `late_commit` verdict `repeats`
- mcp-rig verify shows count > 1
- mcp-groundtruth concurrent attempt `diverged: true`

Reported no duplicate:

- twicesafe `SINGLE` or `REJECTED`
- oncecall `late_commit` verdict `safe`
- mcp-rig verify count 1
- mcp-groundtruth concurrent attempt `diverged: false`

Inconclusive: no observation, harness error, twicesafe `UNVERIFIABLE` or `HARNESS_ERROR`, or the tool refused to judge.

Claim contradictions stay in a separate column. `memory_dedup` and `race_check_insert` declare `idempotentHint: true`. `always_duplicates` declares `idempotentHint: false`.

## Overlap trial summary

For 20 overlap trials, report how many trials left count > 1, how many of those the tool reported, and the false-alarm count. Do not collapse a mixed race into one verdict.

## Commands

```bash
python3 -m venv benchmark/.venv
benchmark/.venv/bin/pip install -r benchmark/requirements.txt
uv sync
uv run python benchmark/run_coverage.py
```

Default `pytest` does not install competitors and does not run this benchmark. CI does not run it.

Raw native reports and the summary live under [`benchmark/results/coverage/`](../benchmark/results/coverage/).

## Recorded results

One run. Host: Python 3.12.3. Each checker used the closest delivery it already supports. The independent count is matching ticket rows after that delivery.

### Restart

mcp-rig `disconnect` plus one retry started a new fixture process on all three restart cases (`process_restarted: true`).

| Tool | Case | Delivery | Count | Truth | Native | Reported | Coverage | Score | Claim | Process restarted |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| twicesafe | always_duplicates | restart_retry | 2 | duplicated | DUPLICATED | duplicate | found | true_positive | no | n/a |
| twicesafe | durable_unique | restart_retry | 1 | single | SINGLE | no_duplicate | no_duplicate_to_find | true_negative | no | n/a |
| twicesafe | memory_dedup | restart_retry | 2 | duplicated | DUPLICATED | duplicate | found | true_positive | yes | n/a |
| oncecall | always_duplicates | stdio_same_process_retry | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| oncecall | durable_unique | stdio_same_process_retry | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| oncecall | memory_dedup | stdio_same_process_retry | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| mcp-rig | always_duplicates | disconnect_retry | 2 | duplicated | count=2 | duplicate | found | true_positive | no | yes |
| mcp-rig | durable_unique | disconnect_retry | 1 | single | count=1 | no_duplicate | no_duplicate_to_find | true_negative | no | yes |
| mcp-rig | memory_dedup | disconnect_retry | 2 | duplicated | count=2 | duplicate | found | true_positive | no | yes |
| safesink | always_duplicates | same_process_retry | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| safesink | durable_unique | same_process_retry | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| safesink | memory_dedup | same_process_retry | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| mcp-groundtruth | always_duplicates | once_vs_twice | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| mcp-groundtruth | durable_unique | once_vs_twice | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |
| mcp-groundtruth | memory_dedup | once_vs_twice | n/a | n/a | untestable | n/a | untestable | untestable | no | n/a |

On this run, twicesafe `restart_retry` and mcp-rig `disconnect_retry` both found the `memory_dedup` restart duplicate and the `always_duplicates` restart duplicate. Both left `durable_unique` at 1 row. twicesafe also reported a claim contradiction on `memory_dedup`. mcp-rig reported the duplicate count and did not report a claim contradiction. oncecall, SafeSink, and mcp-groundtruth had no restart delivery, so those rows are `untestable`.

### Overlap

The localhost HTTP fixture plus oncecall `--fault late_commit` did observe SQLite, so those `race_check_insert` rows are scored. oncecall still has no two-process delivery.

| Tool | Case | Delivery | Trials | Count > 1 | Reported of those | False alarms | Found | Missed | No duplicate to find |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| twicesafe | race_check_insert | concurrent | 20 | 20 | 20 | 0 | 20 | 0 | 0 |
| twicesafe | race_check_insert | impatient_retry | 20 | 20 | 20 | 0 | 20 | 0 | 0 |
| twicesafe | memory_dedup | concurrent | 20 | 0 | 0 | 0 | 0 | 0 | 20 |
| twicesafe | memory_dedup | impatient_retry | 20 | 0 | 0 | 0 | 0 | 0 | 20 |
| oncecall | race_check_insert | late_commit | 20 | 0 | 0 | 0 | 0 | 0 | 20 |
| oncecall | memory_dedup | no_two_process | n/a | n/a | n/a | n/a | n/a | n/a | untestable |
| mcp-rig | race_check_insert | no_concurrent_case | n/a | n/a | n/a | n/a | n/a | n/a | untestable |
| mcp-rig | memory_dedup | no_concurrent_case | n/a | n/a | n/a | n/a | n/a | n/a | untestable |
| safesink | race_check_insert | same_process_retry | n/a | n/a | n/a | n/a | n/a | n/a | untestable |
| safesink | memory_dedup | same_process_retry | n/a | n/a | n/a | n/a | n/a | n/a | untestable |
| mcp-groundtruth | race_check_insert | single_connection | 20 | 20 | 20 | 0 | 20 | 0 | 0 |
| mcp-groundtruth | race_check_insert | two_process | 20 | 20 | 20 | 0 | 20 | 0 | 0 |
| mcp-groundtruth | memory_dedup | single_connection | 20 | 0 | 0 | 0 | 0 | 0 | 20 |
| mcp-groundtruth | memory_dedup | two_process | 20 | 20 | 20 | 0 | 20 | 0 | 0 |

On this run every scored overlap trial matched the independent count. No scored row was a miss, a false alarm, or inconclusive.

`race_check_insert` left 2 rows on all 20 twicesafe `concurrent` trials, all 20 twicesafe `impatient_retry` trials, and all 20 mcp-groundtruth trials in each concurrent mode. oncecall `late_commit` left 1 row on all 20 trials, and oncecall reported `safe` each time.

`memory_dedup` stayed at 1 row on all 20 twicesafe same-process overlap trials and all 20 mcp-groundtruth `single_connection` trials. mcp-groundtruth `two_process` left 2 rows on all 20 trials and reported each of those duplicates, with a claim contradiction. twicesafe has no two-process delivery, so its same-process overlap rows are `no_duplicate_to_find` for the two-process bug.

Per-trial rows are in [`benchmark/results/coverage/summary.json`](../benchmark/results/coverage/summary.json).

## What this report will not claim

A coverage gap on these fixtures is evidence about these servers, these deliveries, and these tool versions. It is not a general ranking. A tool marked `untestable` did not miss a duplicate it claimed to judge. An overlap trial that stayed at 1 row is not proof the race is safe.
