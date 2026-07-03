# Current Milestone

**Active:** S1.5 — Timeline UI (trace list, canvas timeline, inspector, live view)

Done: S1.1 scaffold · S1.2 core (90 tests) · S1.3 SDK (224) · S1.4 local server (306):
ingest (protobuf EventBatch + JSON, 207 semantics), blobs, SQLite TraceStore, finalization
with replayability scoring, query API (/api/v2 traces|events|score|meta), WS live tail,
`tracelens ui` CLI, spool import. E2E: record_demo → server → queryable trace, score 96/sound.

Known polish items (do NOT lose):
- [ ] SDK should emit RegisterBoundary for its own built-ins (workflow:*, memory:* via
      wrap_memory, step declarations) — currently costs every trace −2/boundary as
      UNSPECIFIED (demo scores 96 instead of 100)
- [ ] Dedicated error codes for event-oversize vs batch-oversize vs blob-oversize and
      blob write-integrity (TLP-4003/4005 currently reused; add to SPEC_8 appendix same PR)
- [ ] uncaptured_nondeterminism + unsynced_concurrent_writes facts wired but never set
      (need detection signals; SPEC_2 §7.5/A-R1.6)
- [ ] PRIVACY: SDK `redact` config param exists but is NOT wired into the emit path —
      connect tracelens_core.redaction.apply_profile before value capture (S1.7)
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
- [ ] Vite + React 18 + TS scaffold under ui/, built bundle served by FastAPI at /
- [ ] Design tokens + dark/light themes per SPEC_6 §21.1
- [ ] Trace list (virtualized, filters, aggregate strip placeholder, ScoreRing)
- [ ] Trace detail: canvas waterfall timeline, SpanTree, Inspector tabs (Overview/Input/
      Output/Raw/Provenance), payload renderers (chat messages, doc lists)
- [ ] Live view over WS; onboarding empty state with live first-event flip
- [ ] Playwright e2e on demo data; `tracelens ui` opens browser to working UI

Exit criteria: golden-demo trace fully inspectable in browser at 60fps; onboarding
empty-state flip works; Playwright suite green in CI.

Next: S1.6 (adapters wave 1 + golden bundles — unlocks the verify gate).
