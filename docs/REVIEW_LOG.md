# Review Log

## R1 — Cross-model review (GPT/Codex), 2026-07-02

Packet: master index + SPEC_2 + SPEC_5. Amendments A-R1.1..15 appended to SPEC_2/SPEC_5.
Verdicts (nothing merged silently):

| # | Finding (severity) | Verdict | Disposition |
|---|---|---|---|
| C1 | Streaming model calls not replayable | **Accept** | A-R1.1: ModelStreamChunk + STREAMING-UNCAPTURED −10 |
| C2 | Ledger keying order-fragile; global ordinal races under concurrency | **Accept-modified** | Per-actor ordinal + digest verify; recorded span_id rejected as key (unobservable at live call time). SPEC_2 §7.2 in-place + A-R1.15 |
| C3 | Proto doesn't model START/END uniformly | **Accept as clarification** | A-R1.2: point-atomic classes are ONE POINT event; pair invariant scoped to paired classes. No proto change |
| C4 | Unknown-body forward-compat not buildable | **Accept** | A-R1.3: RawBody + persist original bytes |
| M1 | COFR default too optimistic | **Accept-modified** | A-R1.5: misses + scans + declared capability; COFR stays default (FULL impossible for real shared stores) |
| M2 | derived_from insufficient for edit propagation | **Accept-modified** | A-R1.4: DataRef.kind (data/control/order) + detail; full typed-transform algebra deferred |
| M3 | Concurrency semantics conflict | **Accept-modified** | A-R1.6: storage linearization vs causal replay clarified; UNSYNCED-CONCURRENT-WRITES −5 |
| M4 | Model EXTERNAL vs re-execution without --live contradiction | **Accept** | A-R1.12 [DECISION R1]: model = explicit policy category under budget guard |
| M5 | Redaction/digest identity underspecified | **Accept** | A-R1.8/A-R1.14: pre-redaction digests, documented equality leak, strict = non-matchable |
| M6 | Verification compares too little | **Accept** | A-R1.13: full digest chain |
| M7 | Register-every-boundary unrealistic | **Accept-modified** | A-R1.7: incremental + registry_complete gate for dead-tool rule |
| Minor1 | 128 MiB boundary semantics | **Reject boundary / accept rider** | Boundary stands (shipped+tested; churn > value). A-R1.11 chunked capture accepted |
| Minor2 | Reopen [DECISION]s until G2 | **Reject** | The reopening channel exists and was just used: cross-model review → triage → amendment. Blanket reopening for executors reinvites drift |
| MF1 | Schema-evolution loss | **Accept** | folded into A-R1.3 |
| MF2 | Instrumentation backpressure | **Accept** | A-R1.11 chunked CAS; SDK queues already bounded |
| MF3 | Uninstrumented I/O not evidenced | **Accept** | A-R1.10 UninstrumentedIO event |
| MF4 | Provider snapshot unavailability | **Accept** | A-R1.9 fallback fields; deduction softened to −2 with recorded reason |
| One thing | Stable call identity + typed dependency graph | **Accept in substance** | = C2 + M2 dispositions; full dependency-graph replay contract remains the design direction, implemented incrementally |

Vision impact: none — all accepted findings harden mechanics; premises (immutable trace,
replay-first, lenses, score-gated honesty, gates) unchanged and survived adversarial review.
