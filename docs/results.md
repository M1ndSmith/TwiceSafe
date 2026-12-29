# M4 survey results

This survey ran on 29 December 2026. Each public adapter ran through the real CLI at `--trials 20`. The harness judged every trial from oracle snapshots of files, git refs, or SQLite rows.

A `DUPLICATED` verdict means the oracle counted more matching effects than one call should produce. A claim violation is the extra statement that a duplicate contradicts `idempotentHint: true` or an adapter-declared honoured key. None of the surveyed tools contradicted such a claim.

Zero duplicates in 20 trials has a 95% Wilson upper bound of 0.1611. That is an upper bound, not proof of safety.

## Host and image

- Docker 29.10.2
- Node v25.9.0 on the host; the survey image uses Node v22.24.0
- Python 3.12.3, uv 0.11.14
- Image `twicesafe-m4:local`, built from [`docker/m4.Dockerfile`](../docker/m4.Dockerfile)
- Public servers ran as `docker run --rm -i --network none` with the trial work directory mounted. The harness kills the named container on stop and on `restart_retry`.

Pinned packages in the image:

| Package | Version |
| --- | --- |
| `@modelcontextprotocol/server-filesystem` | 2.6.0 |
| `@modelcontextprotocol/server-memory` | 2.2.4 |
| `@bytebase/dbhub` | 2.9.0 |
| `mcp-memory-keeper` | 0.14.1 |
| `mcp-server-git` | 2026.12.25 |
| `basic-memory` | 1.1.0 |

`mcp-memory-keeper` 0.15.1 was the latest npm release on the survey date. The image and adapter pin 0.14.1.

The image bakes `BAAI/bge-small-en-v1.5` into `/opt/fastembed_cache` so `basic-memory` can embed notes with `--network none`.

## Reproduce

```bash
docker build -t twicesafe-m4:local -f docker/m4.Dockerfile .
uv sync
uv run twicesafe run adapters/filesystem_write_file.py --trials 20 --json write.json --allow-side-effects
uv run twicesafe run adapters/filesystem_append_file.py --trials 20 --json append.json --allow-side-effects
uv run twicesafe run adapters/git_create_branch.py --trials 20 --json git.json --allow-side-effects
uv run twicesafe run adapters/memory_create_entities.py --trials 20 --json memory.json --allow-side-effects
uv run twicesafe run adapters/dbhub_insert.py --trials 20 --json dbhub.json --allow-side-effects
uv run twicesafe run adapters/memory_keeper_save.py --trials 20 --json keeper.json --allow-side-effects
uv run twicesafe run adapters/basic_memory_write.py --trials 20 --json basic-memory.json --allow-side-effects
```

Default `pytest` stays the fixture suite plus oracle and isolation tests. It does not need API keys and does not run this public survey.

## Verified servers

Six public servers were started and judged. Filesystem has two write tools, so the table has seven adapters.

| Adapter | Tool | Live `idempotentHint` | Oracle | Isolation |
| --- | --- | --- | --- | --- |
| `filesystem_write_file` | `write_file` | true | filesystem marker count | container, no network |
| `filesystem_append_file` | `append_file` | false | filesystem marker count | container, no network |
| `git_create_branch` | `git_create_branch` | false | git branch named `repeat-delivery` | container, no network |
| `memory_create_entities` | `create_entities` | true | filesystem marker count | container, no network |
| `dbhub_insert` | `execute_sql` | false | SQLite `tickets.title` | container, no network |
| `memory_keeper_save` | `context_save` | absent | SQLite `context_items.key` | container, no network |
| `basic_memory_write` | `bm_write` | false | filesystem marker count | container, no network |

Launch commands inside the container, before the harness wraps them:

- filesystem: `mcp-server-filesystem <work_dir>`
- git: `mcp-server-git --repository <work_dir>/repo`
- memory: `mcp-server-memory` with `MEMORY_FILE_PATH=<work_dir>/memory.jsonl`
- dbhub: `dbhub --dsn sqlite:///<work_dir>/dbhub.db`
- memory-keeper: `mcp-memory-keeper` with `DATA_DIR=<work_dir>`
- basic-memory: `basic-memory mcp` after `basic-memory project add --local twicesafe <work_dir>/notes`

The filesystem oracle counts marker occurrences. Overwriting a file with the same content leaves one marker, so `write_file` is a correct `SINGLE`. Appending the same text twice leaves two markers, so `append_file` is `DUPLICATED`.

## Verdicts

Each cell is 20 trials. Rate and Wilson interval are the duplication rate for that scenario.

### filesystem `write_file` (`idempotentHint: true`)

Overwrite of the same path and content is one effect.

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| impatient_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| cancel_then_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| restart_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| concurrent | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |

Exit code 0.

### filesystem `append_file` (`idempotentHint: false`)

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| impatient_retry | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| cancel_then_retry | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| restart_retry | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| concurrent | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |

The tool does not claim idempotence. Repeats append a second copy of the marker. Exit code 0.

### git `git_create_branch` (`idempotentHint: false`)

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| impatient_retry | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| cancel_then_retry | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| restart_retry | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| concurrent | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |

The first call creates branch `repeat-delivery`. The repeat returns an error and the oracle still sees one matching branch. Exit code 0.

### memory `create_entities` (`idempotentHint: true`)

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| impatient_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| cancel_then_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| restart_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| concurrent | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |

A second `create_entities` with the same name left one marker in `memory.jsonl`. Exit code 0.

### dbhub `execute_sql` INSERT (`idempotentHint: false`)

The adapter sends `CREATE TABLE IF NOT EXISTS` and `INSERT INTO tickets (title) VALUES ('repeat-delivery')`.

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| impatient_retry | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| cancel_then_retry | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| restart_retry | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |
| concurrent | 0 | 0 | 20 | 0 | 1.0000 | [0.8389, 1.0000] | no |

The tool does not claim idempotence. A repeated INSERT writes a second row. Exit code 0.

### memory-keeper `context_save` (no `idempotentHint`)

The adapter sets `idempotent_hint` to false because the tool listing omitted the annotation. The oracle counts `context_items.key`.

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| impatient_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| cancel_then_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| restart_retry | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| concurrent | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |

Saving the same key twice left one row. Exit code 0.

### basic-memory `bm_write` (`idempotentHint: false`)

The adapter writes title `probe-note` with marker `repeat-delivery` in the content only, so one successful write produces one marker.

| Scenario | SINGLE | REJECTED | DUPLICATED | Other | Rate | Wilson | Claim |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20 | 0 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| lost_reply | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| impatient_retry | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| cancel_then_retry | 0 | 20 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |
| restart_retry | 0 | 16 | 4 | 0 | 0.2000 | [0.0807, 0.4160] | no |
| concurrent | 1 | 19 | 0 | 0 | 0.0000 | [0.0000, 0.1611] | no |

Most repeats returned an error and left one `probe-note.md`. One concurrent trial was `SINGLE`: overlap happened, the second call did not return an error, and the oracle still saw one marker.

Four `restart_retry` trials were `DUPLICATED`. In each of those trials the kill left a temp file such as `.probe-note.md.<hash>.tmp` that still contained the marker, and the retry then wrote `probe-note.md`. The oracle counts every file under the notes directory, so those two files are two effects. The published note stayed one file. `bm_write` declares `idempotentHint: false`, so the duplicate is not a claim violation. Exit code 0.

## Claim contradictions

No surveyed tool produced `DUPLICATED` while declaring `idempotentHint: true` or an honoured key. No maintainer reports were drafted, and no issues were filed.

## Adapter size

Public adapter line counts: `filesystem_write_file` 28, `filesystem_append_file` 28, `git_create_branch` 33, `memory_create_entities` 36, `dbhub_insert` 33, `memory_keeper_save` 32, `basic_memory_write` 79. None exceeds 100 lines.

## Not verified

These servers were started or inspected and then left out of the verdict table.

- `mcp-server-sqlite` 2025.4.25 is archived. `uvx mcp-server-sqlite --db-path <temp>` installed current MCP SDK packages and crashed with `AttributeError: 'Server' object has no attribute 'list_resources'`.
- `@modelcontextprotocol/server-slack` 2025.4.25 is deprecated. It exits unless `SLACK_BOT_TOKEN` and `SLACK_TEAM_ID` are set. This survey does not use production tokens.
- `@modelcontextprotocol/server-github` 2025.4.8 is archived. It lists tools without a token. `create_or_update_file` returned `Authentication Failed: Requires authentication`. Writes need a real GitHub account.
- `ghcr.io/github/github-mcp-server` v2.4.2 starts on stdio without a token. Writes still need a real GitHub account, which this survey does not use.
- Obsidian Local REST API servers need the plugin API key. `mcp-obsidian` 1.0.0 started against a temp vault and listed only `read_notes` and `search_notes`. `obsidian-mcp` 2.0.1 started against a temp vault and listed `obsidian_create_note`, but it was not added to the pinned survey image or the 20-trial table.
- `@modelcontextprotocol/server-everything` 2.5.1 requires Node `>=24`. The survey image is Node 22. On the host it listed protocol demo tools such as `echo` and `get-sum`. Those tools do not write durable local state.

The HTTP-log oracle is covered by the local fixture `adapters/http_always_duplicates.py`. No public server in this survey could be pointed at that fake API without keys or network.
