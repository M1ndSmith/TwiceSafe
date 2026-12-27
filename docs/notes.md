# M0 research note

This note records what existing tools and the current protocol actually do, so later milestones can be built against source and spec text. It is research only. No harness code is included.

Sources used:

- `mcp-fault` 0.2.0 sdist from PyPI, SHA-256 `2eb560f579ece54eaaf3a4b11a6c2ac8db09bd4576286278245585c52d80144a`. Wheel SHA-256 `f59b6a1d9e884679a829b76e59ccb38bd8dfa17676aaa80300621d8f17dbae07`. There is no public GitHub repository for this package; the note is from the published source.
- Official MCP Python SDK `mcp==2.4.1`, installed in a local venv. Installed `mcp/client/session.py`, `mcp/client/client.py`, `mcp/client/stdio.py`, `mcp/shared/jsonrpc_dispatcher.py`, and `mcp/shared/dispatcher.py` match GitHub tag `v2.4.1` byte for byte.
- MCP specifications [2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25) and [2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28).

Decision already taken for later milestones: twicesafe will be dual-era. On stdio it will probe with `server/discover`, fall back to `initialize` when the peer is a handshake-era server, and then speak the era the server actually uses.

## 1. What mcp-fault does

`mcp-fault` is a stdio JSON-RPC proxy. A separate client talks to the proxy; the proxy launches an upstream server command and relays newline-delimited frames. The CLI is `mcp-fault proxy --config POLICY --trace trace.jsonl -- <server command>`, plus `mcp-fault report TRACE`.

The runtime dependency list in `pyproject.toml` is only `pyyaml>=6.0`. The package does not import the official MCP SDK. Protocol handling is hand-written JSON-RPC over stdio.

### Placement and process model

`src/mcp_fault/proxy_stdio.py` starts the upstream command with pipes, optionally in a new POSIX session so terminate/kill can reach grandchildren. Two pumps copy frames: client to upstream, and upstream to client. Notifications, server-initiated requests, and methods the proxy does not rewrite are forwarded. The proxy is not itself an MCP client: the demo in `examples/demo_client.py` is a separate handshake client that talks to the proxy.

### Fault injection

`src/mcp_fault/config.py` loads a YAML policy. Fault types:

| Fault | Phase | What the source does |
| --- | --- | --- |
| `latency` | request or response | Sleeps `delay_ms` plus optional jitter, then forwards. |
| `timeout` | request only | Does not forward the request. Waits `timeout_ms` (default 30000). Optionally writes a JSON-RPC error to the client. Trace field `upstream_executed` is `False`. |
| `jsonrpc_error` | request only | Answers the client with a JSON-RPC error and never calls upstream. |
| `malformed_json` | request or response | Writes a truncated JSON frame. |
| `drop_after_exec` | response only | Forwards the request. When the upstream reply arrives, drops it, replaces it with an error, or disconnects the client. |
| `schema_drift` | response | Mutates `tools/list` or `tools/call` result shape. |
| `oversized_output` | response | Pads the result. |

`drop_after_exec` is the lost-reply shape. In `_handle_upstream_line`, once a deferred `tools/call` response arrives, the code sets `executed = ctx.method == "tools/call"`. That flag means “a `tools/call` response was seen on the wire.” The proxy never opens a database, reads a file the tool wrote, or otherwise inspects server state.

Request matching uses method, tool name, and an optional args regex. `src/mcp_fault/faults.py` hashes tool arguments with canonical JSON and SHA-256. Rule firing is seeded: the same seed and the same ordered matching requests produce the same decisions.

### How a “duplicate side effect” is decided

`src/mcp_fault/report.py` reads `trace.jsonl`. For each `(session, tool, args_hash)` it taints the key when a side-effect tool’s upstream execution lost its client-visible success: response dropped, client disconnected, timeout after alleged execution, or an error reply after execution. A later upstream execution of the same key while that taint is set is reported as a duplicate side effect, with execution count, responses seen, and time gap. A later successful client-visible reply clears the taint, so a later intentional repeat is not flagged.

Side-effect tools come from the policy, a CLI list, or `--auto-side-effect-tools`, which marks tools whose `tools/list` annotations have `readOnlyHint: false` and `idempotentHint` not true.

The report can fail CI with `--fail-on-duplicate-side-effect` and `--fail-on-loop`. Exit codes: `0` pass, `1` enabled gate failed, `2` usage/IO error, or `--fail-on-duplicate-side-effect` with no known side-effect tools.

### Demo server and client

`examples/demo_mcp_server.py` is a stdlib handshake server that advertises protocol version `2024-11-05`. `create_ticket` appends to an in-memory dict and is annotated `idempotentHint: false`. `examples/demo_client.py` runs a naive retrier (retry `create_ticket` after timeout or error) and a single-shot client, then checks report exit codes `1` and `0`.

### What this means for twicesafe

mcp-fault measures client retry behaviour through a proxy trace. Duplicate detection is “the same tool and argument hash ran upstream again after a lost or failed reply,” inferred from forwarded `tools/call` traffic.

twicesafe is the client. It starts the server, delivers one tool call under a scripted repeat pattern, and judges the outcome from oracle snapshots of real state before and after the trial. A second identical call is an observation. Whether that observation contradicts a server claim (`idempotentHint: true`, or an adapter-declared honoured key) is a separate statement. A plain create with no idempotency key is expected to duplicate.

twicesafe will not reuse mcp-fault’s proxy placement, YAML fault policies, args-hash retry loops, or trace-only duplicate rule.

## 2. What the Python SDK exposes

Installed package: `mcp` 2.4.1. Protocol versions in `mcp_types/version.py`: handshake era `2024-11-05` through `2025-11-25` (`LATEST_HANDSHAKE_VERSION = "2025-11-25"`), modern era `2026-07-28` (`LATEST_MODERN_VERSION = "2026-07-28"`).

### Request IDs

Public client methods do not take or return a JSON-RPC request id.

- `ClientSession.send_request` (`mcp/client/session.py` lines 563–570) takes a typed request, a result type, an optional read timeout, HTTP metadata, and a progress callback.
- `ClientSession.call_tool` (same file, around line 1167) takes tool name, arguments, timeout, progress callback, and `_meta`. It calls `send_request`. The returned value is the tool result.
- `ClientSession._request_raw` (lines 627–651) builds `CallOptions` with timeout, progress, and HTTP resumption hints. It never sets `request_id`.

The lower-level dispatcher can choose an id. `CallOptions.request_id` in `mcp/shared/dispatcher.py` (lines 83–98) says a caller may supply the id. `JSONRPCDispatcher.send_raw_request` (`mcp/shared/jsonrpc_dispatcher.py` lines 355–370) uses that id when present, and otherwise mints one. `_allocate_id` (lines 817–819) increments `_next_id`, which starts at `0` (line 321), so the first minted id is `1`. Integer ids may be minted again after the earlier request has finished. Collision with an in-flight id raises `ValueError`.

`ClientSession` does not expose that dispatcher option on `call_tool` or `send_request`. Scenario code that must name the id of an in-flight call, discard a reply, or cancel a specific id cannot do that through the public session API.

### Cancellation

On abandon, the dispatcher sends `notifications/cancelled` with `requestId` and `reason` (`_cancel_outbound`, lines 872–880), unless `cancel_on_abandon` is false.

- Default `cancel_on_abandon` is true (`mcp/shared/dispatcher.py` lines 104–108; `_plan_outbound` in the dispatcher).
- `initialize` and `server/discover` set `cancel_on_abandon` false (`session.py` lines 186–187 and 860–862).
- A read timeout sends the courtesy cancel, then raises `RequestTimeoutError` (dispatcher lines 427–448).
- Cancelling the task that awaits the request also sends the courtesy cancel (lines 449–458).

On a modern connection, `session.py` lines 178–183 say the streamable HTTP transport translates that courtesy cancel into aborting the request POST, because the 2026 HTTP wire has no client-to-server notifications.

There is no public cancel handle on `ClientSession`. Giving up means cancelling the awaiting task or letting `read_timeout_seconds` expire, and both paths cancel the server request.

The SDK server, on receiving `notifications/cancelled`, interrupts the handler by default (`peer_cancel_mode="interrupt"`) and does not write a response for that id.

### Timeouts

`ClientSession.__init__` defaults `read_timeout_seconds` to `None` (lines 418, 436). `None` means no session timeout. `_request_raw` copies a timeout into `opts["timeout"]` only when one is set (lines 638–640). `call_tool(..., read_timeout_seconds=...)` overrides the session value for that call.

The dispatcher clock starts after the request write (lines 416–423). Progress notifications can invoke a callback; they do not, in this client path, extend the timeout by themselves.

A timeout is therefore also a cancellation. That is the behaviour the 2025-11-25 lifecycle page and the 2026-07-28 cancellation page recommend. It is the wrong tool for `impatient_retry`, which must leave the first call running and send a second delivery.

### stdio process control

`mcp/client/stdio.py` owns the subprocess. Shutdown (`_stop_server_process`, lines 288–307) closes stdin, waits `PROCESS_TERMINATION_TIMEOUT` (2.0 seconds), then kills the process tree (`FORCE_KILL_TIMEOUT` 2.0 seconds). The public `stdio_client` context manager always runs that shutdown on exit. There is no public API to kill the process at the moment an oracle observes an effect, then start a fresh process and resend.

### Era negotiation

`Client.mode` defaults to `"auto"` (`mcp/client/client.py` lines 383–390). On enter, `"legacy"` calls `session.initialize()`, `"auto"` calls `negotiate_auto`, and a modern version string adopts that version (`client.py` lines 580–585).

`negotiate_auto` (`mcp/client/_probe.py`) probes `server/discover` at `2026-07-28`. A valid modern discover result is adopted. Most probe errors fall back to `initialize()`. A `-32022` whose `supported` list is modern-only and disjoint from this client is a hard failure.

`initialize()` offers `LATEST_HANDSHAKE_VERSION` (`2025-11-25`) and then sends `notifications/initialized` (`session.py` lines 766–787).

### Why scenario delivery needs a small JSON-RPC driver

The brief requires control the public SDK client does not give:

- Choose and record the JSON-RPC id of each delivery, and resend with a new id.
- Receive a reply and discard it, without treating that as a timeout and without sending `notifications/cancelled`.
- Leave the first call in flight and send a second identical call (`impatient_retry`, `concurrent`).
- Send `notifications/cancelled` for a known id, then resend, without the SDK’s timeout path.
- Kill the server process once the oracle shows the effect, restart it, and resend (`restart_retry`).
- Drive both protocol eras, including per-request `_meta` on 2026-07-28.

A small stdio JSON-RPC driver can do that. The official SDK remains appropriate later for paths that do not need those controls, such as listing tools, provided that path does not hide ids, cancellation, or process lifetime. The driver decision will be re-checked against this installed tree when M2 starts.

## 3. Where the spec and this brief disagree

These are recorded so later milestones do not silently pick one reading.

### Duplicate detection is absent from the protocol

Neither 2025-11-25 nor 2026-07-28 defines retry, execute-once, or duplicate-detection semantics for `tools/call`. From the server’s side, a lost reply followed by a resend is two identical calls. A create tool with no idempotency key is expected to produce two effects.

[modelcontextprotocol#3394](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/3394) asks whether the spec should document that a lost mutating `tools/call` leaves the outcome ambiguous. The issue states that current behaviour is spec-permitted. [VapiAI/mcp-server#96](https://github.com/VapiAI/mcp-server/issues/96) reports the same shape: a client re-send of `create_call` after timeout produced a second `POST /call`.

The brief already requires reports to state what was observed and whether that contradicts a server claim. Calling every duplicate a bug would contradict the spec.

### `idempotentHint` is a hint

Both schema texts say all `ToolAnnotations` properties “are not guaranteed to provide a faithful description of tool behavior.” `idempotentHint`, when true, means “calling the tool repeatedly with the same arguments will have no additional effect.” The default is false. The tools pages say clients MUST treat annotations as untrusted unless they come from trusted servers.

The brief raises a claim violation when a tool declares `idempotentHint: true`, or the adapter declares a key is honoured, and any trial is `DUPLICATED`. That is a contradicted claim. The spec does not make the hint a protocol obligation, and it does not define a standard idempotency key field.

### Request ID uniqueness changed

- 2025-11-25 overview: the request ID MUST NOT have been previously used by the requestor within the same session.
- 2026-07-28 overview: the request ID MUST NOT match the ID of any other request the sender has issued and not yet received a response for.

The brief’s “resend with a new request ID” satisfies both. Reusing an id after the first reply has arrived is illegal on 2025-11-25 and legal on 2026-07-28. twicesafe will always use a fresh id on resend.

2025-11-25’s session-wide uniqueness is one reason a retry is unrecognisable to a server as a repeat of the earlier call. The JSON-RPC id is a correlation id for one request, not a logical-operation key.

### Lifecycle: “negotiated version” versus per-request metadata

The brief says `cancel_then_retry` should send “the protocol’s cancellation for the negotiated version and transport.”

2025-11-25 has an `initialize` / `notifications/initialized` handshake. Version and capabilities are negotiated once per session.

2026-07-28 removed that handshake. Every request carries protocol version and client capabilities in `_meta` (`io.modelcontextprotocol/protocolVersion`, `io.modelcontextprotocol/clientCapabilities`). Servers MUST implement `server/discover`. Dual-era stdio clients SHOULD probe with `server/discover` and fall back to `initialize` on a non-modern error or timeout.

Later milestones will treat “negotiated version” as “the protocol era and version in use for this connection,” discovered as above.

### Cancellation depends on version and transport

stdio, both revisions: cancel an in-flight request with `notifications/cancelled` naming the request id. Servers SHOULD stop work and, on 2026-07-28 stdio, MUST NOT send any further messages for that request. Servers MAY ignore a cancel if the request is unknown, already finished, or cannot be cancelled. Both parties MUST handle the race where cancel arrives after the effect and possibly after the reply.

So `cancel_then_retry` can still yield one effect or two. A finished handler may ignore the cancel. A handler that stops early may yield `MISSING` or `SINGLE` depending on whether the resend runs.

Streamable HTTP changed:

- 2025-11-25: disconnection SHOULD NOT be treated as cancellation. To cancel, the client SHOULD send `notifications/cancelled`. Streams may be resumable with `Last-Event-ID`.
- 2026-07-28: this revision defines no client-to-server notifications over Streamable HTTP. Closing the SSE response stream is the cancellation signal. No `notifications/cancelled` is required or expected. `Last-Event-ID` resumability was removed. A broken response stream loses the in-flight request; the client MUST re-issue it as a new request with a new id.

SDK 2.4.1 documents that its HTTP transport turns a courtesy `notifications/cancelled` into aborting the POST. That is an SDK mapping onto the 2026 HTTP rule. It matters at M5, when Streamable HTTP is in scope. M1–M3 are stdio, where both revisions use `notifications/cancelled`.

### Timeouts recommend cancellation; `impatient_retry` must not cancel

2025-11-25 lifecycle Timeouts: when a request has not received a response in time, the sender SHOULD issue a cancellation notification and stop waiting.

2026-07-28 cancellation Timeouts: the same SHOULD, spelled as `notifications/cancelled` on stdio and closing the response stream on Streamable HTTP.

The brief’s `impatient_retry` resends while the first call is still running. That path must keep waiting on the first id, or at least must not cancel it, and must send the second call with a new id. Using the SDK read timeout would cancel the first call and change the scenario.

### Restart and retry

2026-07-28 stdio Unexpected Termination: if the server process exits, the client SHOULD restart it. In-flight requests are lost and the client can retry them against the fresh process. The spec does not say that retry is effect-safe. `restart_retry` exists to observe whether the effect happens once or twice across that kill and resend.

### Streamable HTTP session and redelivery (M5)

2025-11-25 Streamable HTTP may assign `Mcp-Session-Id`, offer a GET SSE stream, and optionally redeliver with `Last-Event-ID`. 2026-07-28 removed protocol-level sessions, the GET stream, and SSE resumability. A 2026 client that loses a reply re-issues with a new request id. That re-issue is the same duplicate-delivery hazard as stdio resend.

### Multi Round-Trip Request retries are a different retry

On 2026-07-28, a server may answer `tools/call` with `resultType: "input_required"`. The client retries the original request with `inputResponses` and optional `requestState`. The JSON-RPC id MUST be different, because the two requests are independent. That retry is part of completing one logical call. It is not a lost-reply resend, and twicesafe scenarios should not treat an MRTR continuation as a duplicate delivery.

## Implications for later milestones

- M1 fixtures can start as dual-era or as handshake-era servers; the M2 driver must speak both eras.
- M2 scenario delivery will use a JSON-RPC stdio driver, for the reasons in section 2.
- Verdicts stay observational. `DUPLICATED` means more effects than one call should produce. A claim violation is the extra statement that this contradicts `idempotentHint: true` or an adapter-declared honoured key.
- Zero duplicates in N trials is an upper bound, not proof of safety. The spec does not provide a protocol mechanism that would make such a proof possible.
