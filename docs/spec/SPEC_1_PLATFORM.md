<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part I — Product & Platform

## 1. Overview

Every AI workflow — regardless of framework — is normalized into a stream of typed, immutable execution events. The trace is not something you merely look at; it is something you **execute against**. The platform is designed replay-first: a trace sufficient for sound replay is trivially sufficient for debugging, profiling, and linting.

Capabilities, all views over the same trace store:

1. **Timeline (Debugger)** — DevTools-style inspection of a single run: what happened, in what order, with full inputs/outputs.
2. **Profiler** — latency/cost/token/context analysis: flame graph, critical path, parallelism opportunities, cache efficiency.
3. **Experiments (Replay)** — freeze a production trace into a portable bundle; rehydrate it in a local sandbox; hit Play; change model/prompt/temperature/documents/tool outputs/thresholds/memory; compare.
4. **Health (Linter)** — architectural findings across trace history: dead tools, missing fallbacks, unreachable thresholds, prompt duplication, unbounded memory, context-overflow risk.
5. **Cross-cutting** — TQL search, run diff, deterministic RCA, AI explanations, annotations, live tail.

**Tiers (open-core):**

| Tier | Distribution | Features |
|---|---|---|
| **Free (OSS, Apache-2.0)** | `pip install tracelens`, single process, local browser UI | SDK (observe+record), adapters, SQLite+local CAS, all four lenses locally, freeze/replay/sandbox, diff, RCA, local AI explanation (BYO key) |
| **Pro (hosted)** | app.tracelens.dev | + cloud storage, orgs/teams, TQL at scale, retention, alerts, CI integration, shareable traces/bundles, collaboration |
| **Enterprise** | On-prem (Helm) or dedicated | + SSO (OIDC/SAML), RBAC (incl. freeze permission), audit logs, PII redaction profiles, data residency, air-gap |

**Non-goals (v1):** prompt registry, eval framework, fine-tuning, generic APM, environment materialization (container rebuilds from manifests), multi-service bundle semantics, mobile UI.

## 2. Technology Stack

| Component | Choice **[DECISION]** | Rationale |
|---|---|---|
| Protocol | proto3 canonical (`tlp.v2`), proto3-JSON dialect for debug/ingest | Replay depends on byte-stable hashing + disciplined field evolution |
| Canonicalization | RFC 8785 (JCS) for JSON values; raw bytes for binary; sha256 digests | Ledger matching requires canonical hashes |
| Primary SDK | Python ≥ 3.9 (`httpx`, `pydantic`; generated protos) | AI ecosystem is Python-first |
| Secondary SDK | TypeScript (Node ≥ 18, edge-capable) | Vercel AI SDK / LangChain.js |
| Server | Python 3.11+, FastAPI + Uvicorn | Shares models with SDK via `tracelens-core` |
| Local storage | SQLite (WAL) + file CAS (`~/.tracelens/blobs`) | Zero-config |
| Hosted storage | PostgreSQL 15+ (control plane + small orgs) via asyncpg/SQLAlchemy Core | |
| High volume | ClickHouse 24+ | Event volume |
| Object store | S3-compatible (cloud CAS + bundles); filesystem locally | |
| Storage abstraction | async `TraceStore` + `BlobStore` interfaces | One API layer over three backends |
| Queue (cloud) | Redis Streams | Ingest buffering, alert evaluation |
| UI | React 18 + TS + Vite, Tailwind, TanStack Query/Router/Virtual, Zustand, shadcn/ui | DevTools density |
| Timeline/flame rendering | Custom canvas renderer (shared by Timeline + Profiler) | Core differentiator |
| UI distribution | Static bundle inside the Python wheel, served by FastAPI | `tracelens ui` = one command |
| AI explanation | Anthropic default (`claude-sonnet-4-5`), pluggable (openai/ollama/custom) | BYO key in Free |
| Sandbox runtime | Python package `tracelens-sandbox`; socket-guard via `sys.addaudithook` + optional `socket` patch | |
| Bundle signing | ed25519 (org key; local key auto-generated) | Tamper-evidence |
| Auth (cloud) | API keys (ingest), httpOnly JWT sessions (UI), authlib OIDC + python3-saml (EE) | |
| Packaging | uv workspaces (Python) + npm workspaces (TS); monorepo | |
| Lint/tests | ruff, biome; pytest(-asyncio), vitest, Playwright; testcontainers | |
| CI/CD | GitHub Actions; Docker + Helm; docker-compose quickstart | |

## 3. Repository Layout

```text
tracelens/
├── proto/tlp/v2/tlp.proto            # SOURCE OF TRUTH; codegen → python + ts in CI
├── packages/
│   ├── tracelens-core/               # generated models, canonicalization (JCS), sha256/CAS,
│   │   └── src/tracelens_core/       # ULID+lamport, pricing.json, redaction detectors,
│   │                                 # replayability score calculator, EnvManifest collection
│   ├── tracelens-sdk/                # public API, context (contextvars), buffering client,
│   │   └── src/tracelens/            # transports (http/file/sqlite/stdout), record-mode:
│   │                                 # checkpoints, COFR stores, clock/rng/uuid capture,
│   │                                 # prompt() provenance helper, rolling failure buffer,
│   │                                 # socket audit hook, replay-context interception shims
│   ├── tracelens-sandbox/            # ESB reader/writer, ledger, harness runner, verifier,
│   │   └── src/tracelens_sandbox/    # VirtualStore, divergence engine, anchor alignment
│   ├── tracelens-adapters/           # openai/, openai_agents/, anthropic/, litellm/,
│   │   └── src/tracelens_adapters/   # langgraph/, crewai/, mcp/, ollama/, vllm/, otel/
│   ├── tracelens-server/
│   │   └── src/tracelens_server/     # app.py, ingest/, api/, ws/, storage/{sqlite,postgres,
│   │                                 # clickhouse}, cas/, bundle/ (freeze service), replay/
│   │                                 # (trace-only simulator), diff/, rca/rules/, explain/,
│   │                                 # search/ (TQL), lenses/{profiler,health}, auth/, alerts/,
│   │                                 # audit/ (ee hooks)
│   └── tracelens-cli/                # typer app
├── sdk-js/                           # @tracelens/sdk, @tracelens/adapters-*
├── ui/                               # React app → built into tracelens-server/static/
├── ee/                               # SSO, RBAC, audit, redaction profiles (commercial license)
├── deploy/{docker,compose,helm}/
├── examples/                         # runnable per-adapter apps → golden bundles
├── docs/                             # incl. adapters.md, otel-mapping.md, replay-contract.md
└── scripts/codegen.py                # proto → pydantic/TS; drift check in CI
```

Licensing: everything outside `ee/` Apache-2.0; `ee/` source-available commercial (Elastic-style).

## 4. System Architecture

### 4.1 Local mode — single process

```text
user's AI app ──(SDK: in-proc or HTTP :9090)──► tracelens ui (FastAPI)
                                                  ├── SQLite  ~/.tracelens/tracelens.db
                                                  ├── CAS     ~/.tracelens/blobs/
                                                  └── bundles ~/.tracelens/bundles/
browser ◄── http://localhost:9090 (UI + API + ingest + WS, one port)
tracelens sandbox run bundle.esb ──► harness process (user code + interception) ──events──► :9090
```

SDK fallback when server unreachable: JSONL spool `~/.tracelens/spool/`, imported at next server start.

### 4.2 Cloud mode

```text
SDKs ──HTTPS──► ingest-gw (stateless ×N: auth, validate, enqueue) ──► Redis Streams (per-org)
                                                                        │ consumer group
                                                                        ▼
                                                                  ingest-worker (batch)
                                                                        ├─► Postgres (control plane; events for small orgs)
                                                                        ├─► ClickHouse (events at scale)
                                                                        └─► S3 CAS (blobs, checkpoints, bundles)
UI ──► api (×N) ──► stores
        ├─► freeze-worker (builds ESBs: closure check, redaction, sign)
        ├─► replay-worker (trace-only simulator; provider calls)
        ├─► alert-evaluator (tails stream)
        └─► explain (LLM providers)
```

**[DECISION]** Postgres always present in cloud (control plane). ClickHouse when org >1M events/day or opt-in. Harnessed sandboxes run **only on developer machines** — the cloud never executes user code (v1).

### 4.3 Data-flow guarantees

At-least-once ingest; dedupe on `event_id` (idempotent insert). Out-of-order tolerated everywhere; authoritative order is `(lamport, actor_id, seq)`, never wall time. Trace finalization on `workflow END` or idle timeout (`trace_idle_timeout_s`, default 900). SDK never blocks the host app (bounded queue, background flush, drop-oldest with counter). Traces are append-only and immutable; all analyses (scores, findings, RCA) are derived, versioned, recomputable.

---