# Assurance Interchange adoption

TraceLens adopts Assurance Interchange Contract (AIC) v0.1 only at its import/export boundary.
The canonical contract is maintained in the sibling `assurance-interchange-contract` repository;
this repository pins its raw SHA-256 digest in `ASSURANCE_ADOPTION.json`.

TraceLens remains the sole semantic authority for TLP, ESB verification, capture, replay,
divergence, and containment claims. AIC adapters must call TraceLens' existing canonicalizer and
native verifier. They must not rewrite native bytes, treat a trace ULID as content identity, or
infer trust from an embedded signing key.

Run the shared suite from this repository:

```bash
../assurance-interchange-contract/.venv/bin/aic conformance \
  --adoption ASSURANCE_ADOPTION.json
```

Run the real ESB binding check in the TraceLens environment:

```bash
PYTHONPATH=../assurance-interchange-contract/src:packages/tracelens-core/src:packages/tracelens-sandbox/src \
AIC_TRACELENS_ESB=examples/golden/openai.esb \
.venv/bin/pytest ../assurance-interchange-contract/tests/test_tracelens_adapter.py
```

AIC is not a runtime dependency. TraceLens continues to record, inspect, and replay when the
contract repository and every other participant are absent.
