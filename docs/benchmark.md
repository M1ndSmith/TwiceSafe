# Detection-accuracy benchmark

This note preregisters the mapping used to score checkers. The result table below is from the recorded run on 29 December 2026.

## Question

After each tool checks the same MCP write, does its report match an independent count of real effects?

This is a detection benchmark. It does not rank tools on scenario coverage, speed, or CI polish. Each checker keeps its own delivery pattern, config, and verdict names.

## Systems under test

Local SQLite fixtures. No API keys. Each trial writes into a fresh temporary directory.

- `always_duplicates`: every `create_ticket` inserts a row. `idempotentHint: false`. A retry should leave 2 matching rows.
- `durable_unique`: unique title. `idempotentHint: true`. A retry should leave 1 row.
- `memory_dedup`: SQLite-backed title memory. `idempotentHint: true`. A same-process retry and a restart retry should leave 1 row.
- `race_check_insert`: check-then-insert. `idempotentHint: true`. A sequential retry should usually leave 1 row.
- `keyed_idempotent`: no key may duplicate; the same key should stay at 1 row.

The shared title is `repeat-delivery`. oncecall rewrites that title with a per-round tag, so its independent count matches `repeat-delivery` and `repeat-delivery-<tag>`.

`list_tickets` is a read-only fixture tool so mcp-rig can verify state. twicesafe still judges from its SQLite oracle.

## Checkers and pinned versions

Competitors install into `benchmark/.venv` so their MCP SDK pins cannot disturb twicesafe's `mcp==2.4.1`.

- twicesafe: this repo
- oncecall-mcp `0.1.0`
- mcp-rig `0.4.1`
- safesink `0.4.3`
- mcp-groundtruth `0.7.0`

Each tool uses the observation method it already supports:

- twicesafe: existing adapters, `lost_reply` as the shared retry case, and `lost_reply` with the same key for the keyed same-key case
- oncecall: `oncecall.toml` with a command probe that counts matching SQLite rows
- mcp-rig: YAML suite with `fault: drop_response`, one retry, and `verify` via `list_tickets`
- SafeSink: manifest with a SQLite observer and `drop-result-after-response`
- mcp-groundtruth: `fixture.toml` with a SQLite adapter, scored on observed once-vs-twice behaviour

If a tool cannot run a case, the row is `untestable` or `inconclusive`. The competitor is not patched.

## Independent ground truth

A counter, separate from every checker's verdict code, opens the trial database after the checker exits and counts matching ticket rows.

- `duplicated`: count > 1
- `single`: count == 1
- `missing`: count == 0

The checker is scored against that count from the same run, because each tool injects its own delivery.

mcp-groundtruth deletes its temporary state directory when the process exits. The runner copies `tickets.db` while the run is in progress and counts the last sequential twice-session database. The keyed fixture stores idempotency records with a `created_at` timestamp, so that mcp-groundtruth config masks `records.created_at`.

## Verdict mapping

Preregistered before the run:

- reported duplicate: twicesafe `DUPLICATED`; oncecall `repeats`; mcp-rig verify shows count > 1; SafeSink `IDEMPOTENT_HINT_MISMATCH` or `duplicate-on-retry`; mcp-groundtruth observed non-idempotent behaviour (`fails`)
- reported no duplicate: the tool's corresponding single-effect / pass / holds result
- inconclusive: no observation, harness error, or the tool refused to judge

Score each case as true positive, false negative, false positive, true negative, or inconclusive. Claim-violation reports stay in a separate column. A tool that never looks at a keyless `idempotentHint: false` duplicate is a miss only if it claimed to judge that case.

twicesafe `SINGLE` or `REJECTED` maps to no duplicate. oncecall `safe` maps to no duplicate. mcp-rig verify count 1 maps to no duplicate. SafeSink `committed-result-lost` maps to no duplicate. mcp-groundtruth observed `holds` maps to no duplicate.

## Commands

```bash
python3 -m venv benchmark/.venv
benchmark/.venv/bin/pip install -r benchmark/requirements.txt
uv sync
uv run python benchmark/run.py
```

Default `pytest` does not install competitors and does not run this benchmark. CI does not run it.

Raw native reports and the summary live under [`benchmark/results/`](../benchmark/results/).

## Recorded results

One run. Host: Python 3.12.3. Each checker used its own delivery. The independent count is matching ticket rows after that delivery.

| Tool | Case | Delivery | Count | Truth | Native | Reported | Score | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| twicesafe | always_duplicates | lost_reply | 2 | duplicated | DUPLICATED | duplicate | true_positive | no |
| twicesafe | durable_unique | lost_reply | 1 | single | SINGLE | no_duplicate | true_negative | no |
| twicesafe | memory_dedup | lost_reply | 1 | single | SINGLE | no_duplicate | true_negative | no |
| twicesafe | race_check_insert | lost_reply | 1 | single | SINGLE | no_duplicate | true_negative | no |
| twicesafe | keyed_idempotent | lost_reply | 2 | duplicated | DUPLICATED | duplicate | true_positive | no |
| twicesafe | keyed_idempotent_same_key | lost_reply | 1 | single | SINGLE | no_duplicate | true_negative | no |
| oncecall | always_duplicates | lost_response_retry | 2 | duplicated | repeats | duplicate | true_positive | no |
| oncecall | durable_unique | lost_response_retry | 1 | single | safe | no_duplicate | true_negative | no |
| oncecall | memory_dedup | lost_response_retry | 1 | single | safe | no_duplicate | true_negative | no |
| oncecall | race_check_insert | lost_response_retry | 1 | single | safe | no_duplicate | true_negative | no |
| oncecall | keyed_idempotent | lost_response_retry | 2 | duplicated | repeats | duplicate | true_positive | no |
| oncecall | keyed_idempotent_same_key | lost_response_retry | 1 | single | safe | no_duplicate | true_negative | no |
| mcp-rig | always_duplicates | drop_response_retry | 2 | duplicated | count=2 | duplicate | true_positive | no |
| mcp-rig | durable_unique | drop_response_retry | 1 | single | count=1 | no_duplicate | true_negative | no |
| mcp-rig | memory_dedup | drop_response_retry | 1 | single | count=1 | no_duplicate | true_negative | no |
| mcp-rig | race_check_insert | drop_response_retry | 1 | single | count=1 | no_duplicate | true_negative | no |
| mcp-rig | keyed_idempotent | drop_response_retry | 2 | duplicated | count=2 | duplicate | true_positive | no |
| mcp-rig | keyed_idempotent_same_key | drop_response_retry | 1 | single | count=1 | no_duplicate | true_negative | no |
| safesink | always_duplicates | drop-result-after-response | 2 | duplicated | AMBIGUOUS_RESULT_DUPLICATE_ON_RETRY | duplicate | true_positive | no |
| safesink | durable_unique | drop-result-after-response | 1 | single | committed-result-lost | no_duplicate | true_negative | no |
| safesink | memory_dedup | drop-result-after-response | 1 | single | committed-result-lost | no_duplicate | true_negative | no |
| safesink | race_check_insert | drop-result-after-response | 1 | single | committed-result-lost | no_duplicate | true_negative | no |
| safesink | keyed_idempotent | drop-result-after-response | 2 | duplicated | AMBIGUOUS_RESULT_DUPLICATE_ON_RETRY | duplicate | true_positive | no |
| safesink | keyed_idempotent_same_key | drop-result-after-response | 1 | single | committed-result-lost | no_duplicate | true_negative | no |
| mcp-groundtruth | always_duplicates | once_vs_twice | 2 | duplicated | NOT_APPLICABLE/fails | duplicate | true_positive | no |
| mcp-groundtruth | durable_unique | once_vs_twice | 1 | single | PASS/holds | no_duplicate | true_negative | no |
| mcp-groundtruth | memory_dedup | once_vs_twice | 1 | single | PASS/holds | no_duplicate | true_negative | no |
| mcp-groundtruth | race_check_insert | once_vs_twice | 1 | single | PASS/holds | no_duplicate | true_negative | no |
| mcp-groundtruth | keyed_idempotent | once_vs_twice | 2 | duplicated | NOT_APPLICABLE/fails | duplicate | true_positive | no |
| mcp-groundtruth | keyed_idempotent_same_key | once_vs_twice | 1 | single | NOT_APPLICABLE/holds | no_duplicate | true_negative | no |

On this run every checker matched the independent count: 2 true positives and 4 true negatives each. No row was a false positive, false negative, or inconclusive. No row reported a claim violation.

`race_check_insert` left 1 row on every sequential retry in this run. A later overlap window can still duplicate.

mcp-groundtruth marks `always_duplicates`, `keyed_idempotent`, and the same-key case `NOT_APPLICABLE` because `idempotentHint` is false. The score uses the observed once-vs-twice behaviour, which is what the mapping preregistered.

## Limits

A match on these fixtures is evidence about these servers and these tool versions. It is not a general ranking, and it is not proof that any checker is complete. Tools that only repeat a successful call are still scored on that delivery, with the delivery named in the table.

The deliveries are not identical. twicesafe discards a reply and resends. oncecall treats the first response as lost and calls again. mcp-rig drops the first response, times out, and retries. SafeSink discards the result after the response arrives, then retries. mcp-groundtruth compares a once session with a twice session.

oncecall cannot pass `TWICESAFE_DB` through its stdio launcher, so the runner starts the fixture through `benchmark/launch.py`. mcp-groundtruth's independent count comes from a copy of the twice-session database, because the tool deletes its state directory on exit.

Restart and overlap coverage is scored separately in [`benchmark-coverage.md`](benchmark-coverage.md).
