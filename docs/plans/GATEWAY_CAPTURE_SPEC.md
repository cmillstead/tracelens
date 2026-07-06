# Gateway Capture Mode — Implementation Spec (for Codex)

Status: APPROVED for implementation as an independent slice (does not displace
S2.6; low collision — new server subpackage + router mount). Planner-authored.
Reading list: this file + SPEC_2 §7.2 (model boundary fields) + SPEC_4 §12
(ingest/enrichment) + CLAUDE.md rules 6, 9, 11, 14.

## 1. What this is (and is not)

A zero-code capture on-ramp: the user changes their OpenAI/Anthropic base_url to
the local TraceLens server, and every model call is captured as an OBSERVE-mode
trace while passing through byte-transparently.

    agent ──► http://127.0.0.1:9090/gateway/openai/v1/... ──► api.openai.com
                        │ (tee, async)
                        └──► ingest (same process)

NOT: an enforcement point, a cache, a key vault, a rate limiter, a cloud
multi-tenant gateway, or a replay source. Gateway traces are capture_mode=OBSERVE
by definition (no checkpoints, no clock/rng capture, no tool/memory visibility)
=> score 0 / band "observe" — the EXISTING enforcement automatically prevents
replay of gateway traces. Do not special-case this; it falls out. Docs must state
the fidelity ceiling plainly: "gateway mode sees model calls only; for replay,
use the SDK."

## 2. Placement & routing

- New subpackage: packages/tracelens-server/src/tracelens_server/gateway/
  (router.py, upstream.py, capture.py, streaming.py). Mounted by app.py on the
  EXISTING server/port when config enables it. No new process, no new port, no
  new top-level package.
- Routes: /gateway/{upstream_name}/{path:path} where upstream_name is a key in
  config. Ships with two built-ins:
    openai    -> https://api.openai.com     (client base_url .../gateway/openai/v1)
    anthropic -> https://api.anthropic.com  (client base_url .../gateway/anthropic)
- Config (tracelens.toml):
    [gateway]
    enabled = false                      # DEFAULT OFF
    project = "gateway"                  # default project for captured traces
    capture_content = true
    [gateway.upstreams.openai]           # built-ins overridable; extras addable
    url = "https://api.openai.com"       #   (azure / openai-compatible hosts)
    kind = "openai"                      # parser to apply: openai|anthropic|raw

## 3. SECURITY INVARIANTS (each needs a test)

S1. NOT AN OPEN PROXY. Upstream hosts come ONLY from server config. No header,
    query param, or body field may influence the upstream URL. (SSRF)
S2. CREDENTIAL PASSTHROUGH, NEVER CUSTODY. Authorization / x-api-key / api-key /
    cookie headers are forwarded verbatim upstream and are NEVER: written to
    events, logs, CAS, DB, or error messages. Captured request headers record
    the NAMES of stripped credential headers, never values (secret_names style).
    Test greps captured events + logs for a canary key value.
S3. BYTE TRANSPARENCY. Request and response bodies are forwarded unmodified
    (including upstream error bodies and status codes). The gateway never
    injects retries, never rewrites payloads, never swallows upstream errors.
S4. Hop-by-hop headers (Connection, TE, Transfer-Encoding, Keep-Alive, Upgrade,
    Proxy-*) stripped per RFC 9110; Host rewritten to upstream; X-Forwarded-For
    NOT added (localhost tool, don't advertise topology).
S5. CAPTURE NEVER FAILS THE CALL (rule 12 analog). Any exception in the capture
    path is swallow-and-warn-once; the proxied request proceeds. Test: capture
    hook raising on every call while requests succeed.
S6. Gateway inherits the server's bind/auth posture; when server runs with
    --auth, gateway routes require the same bearer token.

## 4. Trace semantics

- Default: ONE trace per proxied call — synthesized workflow_start (workflow
  name "gateway:{upstream}", env "gateway") -> model_request/model_response pair
  sharing a span (SPEC_2 §7.2 pairing) -> workflow_end. capture_mode=OBSERVE on
  every event. sdk = {lang:"gateway", version:<server version>, adapter:
  "gateway/{kind}"}. attributes["gateway"].b = true.
- Optional client correlation headers (all stripped before upstream forward):
    tracelens-trace-id: <ULID>    join multiple calls into one trace
    tracelens-workflow: <name>    workflow name override
    tracelens-session:  <id>      session_id
    tracelens-project:  <slug>    project override (validated against regex)
  When tracelens-trace-id is supplied, the gateway emits workflow_start on first
  sight and relies on the server's idle-timeout finalization (SPEC_1 §4.3) to
  close the trace; it does NOT try to guess the last call.
- Ordering: gateway maintains its own LamportClock + actor_id "gateway"; per-
  trace invocation_index per SPEC_2 §7.2 (per-actor ordinal — one actor here).

## 5. Capture mapping

- kind=openai: parse chat completions request/response into ModelRequest/
  ModelResponse per SPEC_2 §7.2 (reuse tracelens_adapters.openai.mapping pure
  functions — they already map request/response dicts to TLP fields; import
  them, do not duplicate). model_snapshot from response `model`; usage incl.
  cached tokens; tool_calls mapped.
- kind=anthropic: same via the anthropic adapter's mapping functions.
- kind=raw / unparseable bodies / unknown paths under a configured upstream
  (e.g. /v1/models): forward per S3, capture a step span with method, path,
  status, latency, and body as raw Value (bounded per rule 6: >wire-safe ->
  capture_incomplete, since gateway writes through the server's CAS it MAY
  store blobs instead — prefer CAS, it's in-process). NEVER block or drop an
  unknown endpoint.
- Enrichment (cost) happens via the normal finalization path — do not duplicate.

## 6. Streaming (the hard part — read twice)

SSE/streamed responses MUST stream through with minimal added latency:
- Forward each upstream chunk to the client IMMEDIATELY as received (httpx
  streaming request + StreamingResponse); never buffer-then-forward.
- Tee each chunk into an in-memory accumulator (cap: 8 MiB; beyond cap keep
  counting but stop accumulating and mark capture_incomplete=true).
- ttft_ms = first-chunk time. After stream close (or client disconnect —
  capture what was sent, mark response capture_incomplete + detail), assemble
  the final ModelResponse from accumulated deltas using the adapter's existing
  StreamAccumulator. Do NOT emit ModelStreamChunk events in gateway mode
  (observe fidelity; chunk capture is a record-mode concept) — final response
  only.
- Client disconnect mid-stream must cancel the upstream request (no orphaned
  spend).

## 7. Failure mapping (rule 14)

- Upstream returned ANY status: pass through verbatim (S3) — not a gateway error.
- Upstream unreachable / TLS failure / connect timeout: respond 502 with body
  {"error": {"code": "TLP-5031", "message": "gateway upstream unreachable:
  <upstream_name>"}} and ADD TLP-5031 to SPEC_8's appendix in the same PR.
- Read timeout mid-response: terminate the client stream, capture partial with
  capture_incomplete, log-warn-once. Configurable timeouts:
  connect 10s / read 120s (streaming: idle-gap 120s), in [gateway] config.

## 8. CLI & docs

- `tracelens gateway status` — prints enabled/disabled, configured upstreams,
  and the exact base_url lines to paste (openai + anthropic examples in python
  and curl). No enable/disable CLI mutation (config file is the source of truth).
- docs/gateway.md: 10-line quickstart; the fidelity table (gateway=observe,
  score 0, view-only vs SDK=record, replayable); the correlation headers; the
  security invariants in user language ("your API key passes through and is
  never stored").
- ONE_PAGER stays unchanged (gateway is an on-ramp, not the story).

## 9. Tests (minimum)

Unit: header stripping/forwarding matrix; correlation-header parsing incl.
invalid project slug (400 TLP-4001); URL construction can't be influenced by
request content (S1); credential canary never appears in events/logs (S2).
Integration (fake upstream via local ASGI app): non-streaming openai round-trip
-> trace queryable with paired model span + OBSERVE mode + score 0; streaming
round-trip -> chunks reach client incrementally (assert first chunk before
last), final response assembled, ttft recorded; upstream 429/500 pass-through
verbatim; upstream unreachable -> 502/TLP-5031; capture-hook-raises -> calls
still succeed (S5); client disconnect cancels upstream; trace-id correlation
joins two calls into one trace; unknown path (/v1/models) forwards + step span.
Gates: make check, golden-check, verify-gate all stay green (gateway must not
touch replay/verify paths at all).

## 10. Explicit non-goals (do not build)

Request modification/guardrails; response caching; provider-key custody;
retries; load balancing; cloud/multi-tenant gateway; ModelStreamChunk emission;
record-mode gateway traces; WebSocket upstreams; a new process or port.

## 11. Gotchas

- The temptation to "upgrade" gateway traces above observe: resist. Score-0 is
  the honest ceiling and the upsell to the SDK.
- httpx connection pooling: reuse one AsyncClient per upstream (lifespan-owned).
- Content-Length: recompute nothing; stream everything (S3).
- Compressed upstream responses (gzip/br): forward raw bytes + headers
  untouched; decompress ONLY the tee copy for parsing, never the client copy.
