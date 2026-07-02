# Current Milestone

**Active:** S1.4 — local server (ingest, SQLite store, finalization, score wiring)

Done: S1.1 (scaffold) · S1.2 (TLP/2 core, 90 tests) · S1.3 (SDK observe+record, 224
tests total: context/lamport propagation, buffering client with never-crash guarantees,
http/file/stdout transports with spool fallback, full public API, WORKFLOW_START
checkpoint assembly, prompt() provenance via TrackedStr, COFR memory proxy, clock/rng/
uuid capture + opt-in patches, retroactive record buffer with failure/sample triggers,
socket audit hook, examples/record_demo integration-checked).

S1.4 items (reading list: SPEC_4 §12–14 + SPEC_2 §7.1–7.3; see docs/spec/MASTER_SPEC.md):
- [ ] Add Batch message to tlp.proto (additive) + protobuf ingest content-type;
      http transport switches to it (currently JSON array per documented deferral)
- [ ] FastAPI app factory + POST /v1/events (validation, 207 partial failure, enrichment:
      received_at, cost via tracelens_core.cost)
- [ ] PUT/HEAD /v1/blobs/{sha256} backed by tracelens_core.cas.FileBlobStore
- [ ] SQLite TraceStore per SPEC_4 §13.2 DDL + migrations runner
- [ ] Trace finalization job (workflow END or idle timeout): TraceSummary + score via
      tracelens_core.score (facts from events incl. audit log-warns)
- [ ] GET /api/v2 trace endpoints (traces list/detail/events/score) + WS live tail
- [ ] `tracelens ui` CLI entry boots the server (no UI bundle yet — API only)
- [ ] Spool import on startup (SDK file-transport fallback ingestion)

Exit criteria: record_demo app pointed at the running server (http transport) produces
a queryable trace via GET /api/v2/.../traces/{id} with a computed ReplayabilityManifest;
storage conformance suite green on SQLite; 207 semantics tested.

Next: S1.5 (Timeline UI) or S1.6 (adapters wave 1) — order per SPEC_8 §28.
