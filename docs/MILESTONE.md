# Current Milestone

**Active:** S1.7 — OSS polish

Done: S1.1 scaffold · S1.2 core (90 tests) · S1.3 SDK (224) · S1.4 local server (306) · S1.5 Timeline UI:
ingest (protobuf EventBatch + JSON, 207 semantics), blobs, SQLite TraceStore, finalization
with replayability scoring, query API (/api/v2 traces|events|score|meta), WS live tail,
`tracelens ui` CLI, spool import, React timeline/inspector/live UI, Playwright demo-data
e2e. E2E: record_demo → server → queryable trace, score 100/sound after S1 hardening
boundary declarations. S1.6 Adapters wave 1: OpenAI chat+responses, Anthropic
messages, LiteLLM callbacks, LangGraph node/router/checkpointer slice; all ship
optional-dependency-safe installs, fakes, focused tests, and semantic JSONL
golden fixtures.

Known polish items (do NOT lose):
- [x] SDK emits first-seen RegisterBoundary for its own built-ins where it can honestly
      declare classes (workflow, step, memory/cache/state/validation/input, clock/rng/uuid)
- [ ] Dedicated error codes for event-oversize vs batch-oversize vs blob-oversize and
      blob write-integrity (TLP-4003/4005 currently reused; add to SPEC_8 appendix same PR)
- [ ] uncaptured_nondeterminism + unsynced_concurrent_writes facts wired but never set
      (need detection signals; SPEC_2 §7.5/A-R1.6)
- [x] PRIVACY: SDK `redact` config param is wired into value capture for
      none|standard|strict; freeze/export redaction remains S2 scope
- [ ] PRIVACY: document `standard` redaction as STRUCTURED-PII ONLY (regex detectors miss
      names/addresses/free-text); default freeze profile for env=prod should be `strict`
      until NER detection exists; note COFR captures data the workflow READ, beyond prompts

Groundwork already committed for S1.5+ (do not reinvent; extend):
- ui/src/theme/tokens.css (normative), ui/src/lib/api-types.ts,
  ui/src/components/Timeline.contract.md, ui/README.md (scaffold commands)
- search/tql.lark (validated grammar) + search/fields.py whitelist (S1.7)
- tracelens_adapters/base.py contract + openai skeleton + scripts/golden.py +
  docs/adapters.md (S1.6)
- tracelens_sandbox/contracts.py (LedgerKey [DECISION R1], policies, Divergence,
  VerifyReport, ESB constants), rca/finding.py registry, diff/report.py (S2/S3)

S1.5 items (reading list: SPEC_6 §21 + SPEC_4 §14; see docs/spec/MASTER_SPEC.md):
- [x] Vite + React 18 + TS scaffold under ui/, built bundle served by FastAPI at /
- [x] Design tokens + dark/light themes per SPEC_6 §21.1
- [x] Trace list (virtualized, filters, aggregate strip placeholder, ScoreRing)
- [x] Trace detail: canvas waterfall timeline, SpanTree, Inspector tabs (Overview/Input/
  Output/Raw/Provenance), payload renderers (chat messages, doc lists)
- [x] Live view over WS; onboarding empty state with live first-event flip
- [x] Playwright e2e on demo data; `tracelens ui` opens browser to working UI

Exit criteria: golden-demo trace fully inspectable in browser at 60fps; onboarding
empty-state flip works; Playwright suite green in CI.

S1.6 items (reading list: SPEC_3 §11 + SPEC_2 §7.2; see docs/spec/MASTER_SPEC.md):
- [x] Public `openai` adapter name with optional-package safe no-op install
- [x] OpenAI chat.completions sync/async patch, request/response mapping, stream chunks
- [x] OpenAI fake/cassette-style demo and semantic JSONL golden fixture (`make golden-check`)
- [x] OpenAI dynamic registration for offered tool schemas, including never-called tools
- [x] OpenAI responses.create patch once a verified fake/real SDK surface exists
- [x] Real `.esb` golden bundle writer/reader remains S2.1; `make verify-gate` must keep
      the documented skip until verification can honestly run on `.esb` fixtures
- [x] Anthropic messages.create sync/async patch, streaming, tool schemas, fake demo,
      and semantic JSONL golden fixture
- [x] LiteLLM adapter vertical slice
- [x] LangGraph adapter vertical slice

Exit criteria: each shipped adapter has a runnable example, semantic golden fixture,
safe optional dependency behavior, no host-app raises, and complete boundary/value
capture for the supported surface. The replay verification gate is not faked before
real ESB + verifier support lands.

Next: S1.7 (OSS polish).
