# Current Milestone

**Active:** S1.3 — SDK observe+record

Done: S1.1 (scaffold), S1.2 (TLP/2 core: generated proto, FileBlobStore CAS + gc,
value builder with inline/blob/cap semantics, EnvManifest collection, pricing table
+ cost computation, redaction detectors + profiles — 90 tests green).

S1.3 items (reading list: SPEC_3 §9 + SPEC_2 §7; see docs/spec/MASTER_SPEC.md):
- [ ] Context propagation (contextvars trace/span stack; actor_id; lamport clock wiring)
- [ ] Event construction + envelope validation against generated proto
- [ ] Buffering client (bounded deque, background flusher thread, batching, retries, atexit, fork-safety)
- [ ] Transports: http (protobuf+gzip), file (JSONL spool), stdout, none
- [ ] Public API: init/workflow/step/emit + typed helpers per SPEC_3 §9.1
- [ ] prompt() provenance helper; state() registration; wrap_memory() COFR proxy
- [ ] now()/random()/uuid4() capture + opt-in context-scoped patches
- [ ] Retroactive record buffer + triggers (failure/header/sample) per SPEC_3 §9.4
- [ ] WORKFLOW_START checkpoint assembly (state scopes + COFR + envmanifest.collect)
- [ ] Socket audit hook (sys.addaudithook) feeding score facts

Exit criteria: an example app emits a well-formed RECORD-fidelity trace to the file
transport; envelope round-trips through generated proto; SDK emit path <50µs benchmark
test; all CLAUDE.md rule-12 behaviors (never crash/block host) covered by tests.

Next: S1.4 (local server: ingest, SQLite store, finalization, score wiring).
