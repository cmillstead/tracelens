"""OpenAI adapter. Spec: SPEC_3 §11 row 1. Milestone: S1.6.

Mapping (implement EXACTLY; golden test enforces):
  chat.completions.create / responses.create (sync+async+stream) ->
    START: ModelRequest {provider="openai", model_alias, params fully resolved
           (client defaults applied), tools_offered (FULL JSON-schemas, hash+CAS),
           response_format, seed if given, stream flag}
    END:   ModelResponse {content verbatim, tool_calls (id/name/arguments),
           finish_reason, usage (prompt/completion/cached), model_snapshot from
           response.model — if alias unresolved, snapshot_unavailable_reason
           (A-R1.9); ttft_ms on stream (first token), retry_index}
    STREAM: when the host iterates deltas, emit ModelStreamChunk per A-R1.1
           (ordinal, delta, cumulative_digest, coalesce <=100ms/4KiB)
Patch points: openai.resources.chat.completions.Completions.create (+Async),
openai.resources.responses.Responses.create (+Async). Idempotent; unpatch keeps refs.
"""

from tracelens_adapters.base import AdapterBase


class OpenAIAdapter(AdapterBase):
    name = "openai"

    def install(self) -> None:
        raise NotImplementedError("S1.6 — Spec: SPEC_3 §11; module docstring is the mapping")

    def uninstall(self) -> None:
        raise NotImplementedError("S1.6")
