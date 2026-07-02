<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part III — Capture

## 9. Python SDK

Package `tracelens`. Import cost < 50 ms; the SDK must never crash or block the host app (`on_error="warn"` default).

### 9.1 Public API (complete)

```python
import tracelens

tracelens.init(
    project="checkout-agent",            # required
    endpoint="http://localhost:9090",    # cloud: https://ingest.tracelens.dev
    api_key=None,                        # env TRACELENS_API_KEY
    env="dev",
    mode="observe",                      # observe | record
    record_triggers=["failure", "header", "sample:0.01"],  # retroactive-record rules (§9.4)
    capture_content=True, redact=None, sample=1.0,
    max_queue=10_000, flush_interval_s=0.5,
    transport="http",                    # http|file|sqlite|stdout|none
    patch_time=False, patch_random=False, patch_uuid=False,   # record-mode virtualization capture
    socket_audit=False,                  # detect uninstrumented network I/O (score input)
    on_error="warn",
)

# workflow & spans
with tracelens.workflow("support-triage", input=msg, tags=["v2"]) as wf: ...
@tracelens.workflow_fn("support-triage")
def handle(msg): ...
with tracelens.step("rerank", input=docs, determinism="deterministic", effect="pure") as s:
    s.set_output(out); s.metric(saved_ms=120)
@tracelens.step_fn("rerank")
def rerank(docs): ...

# typed helpers (emit correctly-classed boundary events)
tracelens.router_decision(router_name=..., input=..., chosen=..., alternatives=[...], chosen_score=..., threshold=...)
tracelens.validation(validator=..., passed=..., failures=[...], target=span_or_id, action_taken=...)
tracelens.memory_read(store, key, value, hit=True); tracelens.memory_write(store, key, value)
tracelens.cache_hit(name, key, saved_cost_usd=...); tracelens.cache_miss(name, key)
tracelens.state_changed(scope, path, old, new)
tracelens.external_input(kind="webhook.stripe", payload=...)
tracelens.log("warn", "fallback engaged", data={...})
tracelens.emit(body=..., determinism=..., effect=...)          # raw escape hatch

# record-mode primitives
tracelens.prompt(template, **vars)       # renders AND records provenance refs per variable
tracelens.state(scope, obj)              # register state scope for checkpointing
tracelens.now(); tracelens.random(); tracelens.uuid4()   # captured/virtualized versions
tracelens.checkpoint(kind="periodic")    # explicit checkpoint
@tracelens.entrypoint("support-triage")  # registers Play target for harnessed sandbox

# context & lifecycle
tracelens.current_trace_id(); tracelens.current_span_id(); tracelens.trace_url()
tracelens.inject(headers); tracelens.extract(headers)    # cross-service propagation
tracelens.wrap_executor(ex); tracelens.copy_context()
tracelens.flush(timeout_s=5.0); tracelens.shutdown()
tracelens.instrument("openai", "anthropic", "langgraph"); tracelens.uninstrument(...)
```

### 9.2 Client internals

Bounded deque (drop-oldest + counter); background daemon flusher (thread, not asyncio — works in sync apps), batch 500 events / 4 MiB / 0.5 s; `POST /v1/events` protobuf (`application/x-protobuf`) or JSON, gzip; retries 3× exponential on 5xx/429/network, drop-and-log-once on 4xx; `atexit` flush; fork-safe re-arm via `os.register_at_fork`; spool fallback to `~/.tracelens/spool/` (512 MiB cap). Large values: CAS upload `PUT /v1/blobs/{sha256}` (HEAD-check dedupe) before event emit.

### 9.3 Record mode specifics

WORKFLOW_START checkpoint assembled automatically: registered state scopes + COFR store wrappers + EnvManifest collection (git via `git rev-parse` best-effort, `importlib.metadata` package scan, allowlisted env vars). COFR wrapper: `tracelens.wrap_memory(store, name)` returns a proxy capturing first-reads. Clock/RNG/UUID patches are context-scoped (only inside workflow context). Socket audit: `sys.addaudithook` observer flags connect() calls not attributable to an active instrumented boundary → score deduction with stack location.

### 9.4 Retroactive record (the cost answer)

With `mode="observe"` + `record_triggers`, the SDK keeps the current trace's full-fidelity events in a rolling in-memory buffer (cap 256 MiB). On trigger — workflow failure, `tracelens-record: 1` inbound header, or sample hit — the buffer is flushed as RECORD fidelity; otherwise it is discarded at finalization and only observe events ship. Replayable bundles for exactly the traces worth debugging, at ~failure-rate cost.

### 9.5 Config resolution

kwargs > env (`TRACELENS_*`: API_KEY, ENDPOINT, PROJECT, ENV, MODE, DISABLED, CAPTURE_CONTENT, SAMPLE) > `./tracelens.toml` > `~/.tracelens/config.toml` > defaults.

## 10. TypeScript SDK

`@tracelens/sdk` mirrors §9 idiomatically: `init`, `workflow(name, opts, fn)`, `step`, typed helpers, `prompt`, AsyncLocalStorage context (explicit ctx for edge), fetch+keepalive batching, protobuf via `@bufbuild/protobuf`. Record-mode patches limited to what Node allows (no socket audit; `--experimental-loader` optional). Adapters: OpenAI v4, Anthropic, Vercel AI SDK middleware, LangChain.js callbacks (`@tracelens/adapters`).

## 11. Framework Adapters (Python)

Mechanisms: wrap/patch (idempotent monkey-patching via `instrument()`) or native callbacks. Duties for every adapter: emit `RegisterBoundary` for all visible boundaries incl. never-called tools; complete inputs on START (full request; resolved params); complete outputs on END (usage, finish_reason, resolved snapshot); populate `tool_call_id` linkage and provenance refs where the framework routes values; never raise into the host.

| Adapter | Mechanism | Key mappings |
|---|---|---|
| `openai` | patch `chat.completions.create` / `responses.create` (sync/async/stream) | request→ModelRequest (full tools_offered schemas); stream: ttft at first token, END at stream close with accumulated output |
| `openai-agents` | `add_trace_processor` | agent run→workflow; handoffs→router (strategy=llm, chosen=target); guardrails→validation; tools→tool |
| `anthropic` | patch `messages.create`(+stream) | content blocks verbatim; `tokens_cached` from cache_read_input_tokens |
| `litellm` | `CustomLogger` callbacks | provider from litellm_params; router fallbacks→router (strategy=rule) + retry_index |
| `langgraph` | LangChain `BaseCallbackHandler` + node wrapper + checkpointer hook | nodes→step; conditional edges→router (alternatives=possible edges); checkpointer puts→state_change + PRE_SPAN checkpoints; state channels→provenance refs |
| `crewai` | event bus listeners | kickoff→workflow; delegation→router; agent steps→step; tools→tool |
| `mcp` | client-session wrapper + server ASGI middleware | call_tool→tool (kind=mcp); sampling→model; resources→memory READ |
| `ollama`/`vllm` | patch clients / OpenAI-compatible autodetect by base_url | model boundary; seed captured (these are the deterministic replay path) |
| `otel` | OTLP/HTTP receiver `/v1/otlp/traces` + exporter bridge | GenAI semconv (`gen_ai.*`)→TLP/2 at OBSERVE fidelity; unknown spans→step; mapping table in docs/otel-mapping.md |

Each adapter ships a runnable example in `examples/` whose recorded output is a **golden bundle** (§27) — the adapter's acceptance test and the demo data.

---

---

## Amendments — Cross-Model Review R2 (2026-07-02)

**A-R2.1 No dangling CAS refs.** A BlobRef may be emitted ONLY for content that has
been durably stored (local CAS dir or acknowledged PUT /v1/blobs). Until the SDK
ships its uploader (S1.7), store-less capture keeps values INLINE up to the
wire-safe limit (256 KiB) and marks larger values capture_incomplete=true — an
honest hole instead of a lying reference. Conformance test required.

**Status tags (R2/M4):** transport="sqlite" ships S1.7; instrument() targets beyond
"openai" ship S1.6+ per adapter; the TypeScript SDK ships S3.4. Everything else in
§9 is implemented as of S1.4.
