"""Import RCA rule modules so they register with rca.finding.

One module per SPEC_5 §18 rule; deferred rules remain unimported until shipped.
"""

from tracelens_server.rca.rules import (  # noqa: F401
    context_overflow,
    divergence,
    error_chain,
    loop,
    model_fallback,
    rerank_wipeout,
    retrieval_threshold,
    router_threshold,
    tool_ignored,
    unterminated,
    validation_retry_storm,
)
