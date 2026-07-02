/** API types — hand-maintained mirror of the /api/v2 shapes (SPEC_4 §14) and
 * proto3-JSON events (tlp.proto). TODO(S3.4): generate from proto + OpenAPI;
 * until then, this file is the UI's contract and drift here is a bug. */

export interface Envelope<T> { data: T; cursor: string | null }
export interface ApiError { error: { code: string; message: string } }

export type Band = "sound" | "partial" | "experiment-only" | "observe";
export type TraceStatus = "SUCCESS" | "ERROR" | "TIMEOUT" | "CANCELLED";

export interface TraceSummary {
  trace_id: string; workflow_name: string; status: TraceStatus;
  started_at: string; finished_at: string | null; duration_ms: number;
  cost_usd: number; tokens_in: number; tokens_out: number;
  model_set: string[]; error_count: number; event_count: number;
  tags: string[]; env: string; session_id: string | null;
  replay_of: string | null; capture_mode: "OBSERVE" | "RECORD";
  score: number | null; band: Band | null;
}

export interface Deduction { code: string; points: number; detail: string }
export interface ScoreResponse {
  manifest: { score: number; band: Band; deductions: Deduction[]; boundary_coverage_pct: number };
  checklist: (Deduction & { fix_hint: string })[];
}

/** proto3-JSON event envelope, preserved-field-name (snake_case) dialect per
 * [DECISION R2]: the server (tracelens_server.api.router._event_to_json) uses
 * `MessageToDict(event, preserving_proto_field_name=True)`, which emits the
 * .proto's own field/oneof-case names verbatim -- those are already
 * snake_case (proto convention), not proto3-JSON's default lowerCamel
 * mapping. This is THE dialect everywhere: API, spool, golden fixtures, UI
 * types. lowerCamel proto3-JSON is not accepted. */
export interface TlpEvent {
  event_id: string; trace_id: string; span_id: string; parent_span_id?: string;
  actor_id: string; project_id: string; session_id?: string;
  wall_time: string; lamport: string; seq: string;   // uint64 -> string in proto3-JSON
  phase: "POINT" | "START" | "END";
  determinism: string; effect: string; capture_mode: "OBSERVE" | "RECORD";
  attributes?: Record<string, { s?: string; n?: number; b?: boolean }>;
  replay?: { replay_of?: string; source_span?: string; served_from_ledger?: boolean };
  // exactly one body key is present (proto oneof), e.g. "model_request":
  [body: string]: unknown;
}

export const SPAN_CLASS_OF_BODY: Record<string, string> = {
  workflow_start: "step", workflow_end: "step",
  model_request: "model", model_response: "model", model_stream_chunk: "model",
  tool_start: "tool", tool_end: "tool",
  retrieval_start: "retrieval", retrieval_end: "retrieval",
  memory_op: "memory", state_change: "state", cache_op: "cache",
  router: "router", validation: "validation",
  clock_read: "state", random_draw: "state", uuid_gen: "state", env_read: "state",
  input_await: "input", input: "input",
  step_start: "step", step_end: "step",
  error: "error", log: "step", sync: "state",
  checkpoint: "state", register_boundary: "state", uninstrumented_io: "error",
  raw_body: "step",
};
