"""Framework adapter registry namespace. Spec: SPEC_3 §11 (Framework Adapters).

Real adapters (openai, anthropic, langgraph, ...) land in S1.6; this package
currently holds only the `noop` scaffolding adapter used to exercise
`tracelens.instrument()`/`uninstrument()`'s registry/idempotency machinery in
S1.3.
"""

from __future__ import annotations
