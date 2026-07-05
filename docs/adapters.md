# Adapter authoring guide

Contract lives in `tracelens_adapters.base.AdapterBase` (enforced) and SPEC_3 §11
(normative mapping table). Non-negotiables: never raise into the host; RegisterBoundary
for everything visible (incl. never-called tools, A-R1.7); complete inputs/outputs
(resolved params, full tool schemas, model_snapshot or snapshot_unavailable_reason);
tool_call_id linkage; retrieval score/threshold; ModelStreamChunk on consumed streams.

Definition of done for an adapter PR:
1. Mapping implemented per the module docstring (written first, reviewed against SPEC_3 §11).
2. examples/<name>_demo app + bundled fake or vcrpy cassette (no live network in CI).
3. Golden fixture: `make golden`, review the diff, commit examples/golden/<name>.jsonl.
4. `make check` green — and once S2.3 lands, `make verify-gate` green on the bundle.
5. Nightly canary picks it up automatically (workflow matrix includes every DEMOS entry).
