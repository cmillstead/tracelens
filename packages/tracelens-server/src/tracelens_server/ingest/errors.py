"""TLP-4xxx/5xxx error codes used by the ingest path. Spec: SPEC_8 appendix
(CLAUDE.md rule 14 — codes come ONLY from that appendix; this module does not
mint new codes, it only maps ingest-time failure modes onto existing ones).

Deliberate reuse (documented deviations, flagged for a follow-up PR against
SPEC_8 to mint dedicated codes):

- TLP-4003 ("event exceeds wire limit (CAS required)") is used BOTH for a
  single oversized event (>1 MiB serialized) AND, at batch granularity, for a
  batch that exceeds >1000 events or >8 MiB gzipped. The appendix's literal
  text is about a single event; we reuse it for the batch-level reject too
  since it is the closest "wire/size limit" code and the task authorizing
  this module explicitly pre-approved the reuse rather than inventing a new
  code outside the appendix. It is ALSO reused a third way for oversized blob
  PUT bodies (>128 MiB) in tracelens_server.cas — same reasoning.
- TLP-4005 ("blob closure incomplete (freeze)") is reused for write-time CAS
  integrity failures (digest mismatch on `PUT /v1/blobs/{sha256}`) even
  though its literal text is about freeze-time blob-closure completeness.
  It is the closest existing "blob integrity" semantic in the appendix.
- TLP-4001 ("envelope failed validation") is the catch-all for: unparseable
  event bytes/JSON, invalid project_id, and missing required id fields
  (event_id/trace_id/span_id) — all are "envelope failed validation" cases
  per the appendix text, disambiguated only in the human-readable message.
"""

from __future__ import annotations

TLP_4001 = "TLP-4001"  # envelope failed validation
TLP_4002 = "TLP-4002"  # invalid timestamp/lamport
TLP_4003 = "TLP-4003"  # event exceeds wire limit (CAS required) -- dual-purposed, see module doc
TLP_4004 = "TLP-4004"  # TQL parse error
TLP_4005 = "TLP-4005"  # blob closure incomplete (freeze) -- reused for write-time integrity
TLP_4029 = "TLP-4029"  # rate/plan limit; Retry-After set
TLP_4031 = "TLP-4031"  # band insufficient for requested replay/freeze mode
TLP_4040 = "TLP-4040"  # not found
TLP_4093 = "TLP-4093"  # replay budget exceeded
TLP_4220 = "TLP-4220"  # override references unknown span/boundary
TLP_5000 = "TLP-5000"  # internal


class IngestError(Exception):
    """Raised for whole-request (batch-level) ingest rejections. Carries the
    TLP error code + HTTP status the endpoint should return."""

    def __init__(self, code: str, message: str, http_status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def error_body(code: str, message: str, details: dict | None = None) -> dict:
    error = {"code": code, "message": message}
    if details:
        error["details"] = details
    return {"error": error}
