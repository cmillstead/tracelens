# Current Milestone

**Active:** S1.2 — TLP/2 core (S1.1 skeleton is complete via scaffold)

Done by scaffold: repo layout, workspaces, CI, complete tlp.proto, ids/canonical/score
implemented with tests, interface stubs across packages.

S1.2 remaining (see docs/spec/SPEC_2_EVENT_MODEL.md + SPEC_8 §28):
- [ ] Run codegen and commit generated proto code (scripts/codegen.py)
- [ ] CAS: content-addressed blob store (core interface + file backend) with GC hooks
- [ ] Value helpers: inline-vs-blob decision at 4 KiB, digest computation, preview extraction
- [ ] EnvManifest collection (git, packages, allowlisted env vars)
- [ ] Pricing table (pricing.json) + cost computation by provider+model_snapshot
- [ ] Redaction detectors (email/phone/SSN/card) in tracelens_core.redaction

Exit criteria: schema round-trip property tests green on every body type; score fixtures green;
codegen drift check green.

Next: S1.3 (SDK observe+record) — reading list in docs/spec/MASTER_SPEC.md.
