/** API types — hand-maintained mirror of the /api/v2 shapes (SPEC_4 §14) and
 * proto3-JSON events (tlp.proto). TODO(S3.4): generate from proto + OpenAPI;
 * until then, this file is the UI's contract and drift here is a bug. */

export interface Envelope<T> { data: T; cursor: string | null }
export interface ApiError { error: { code: string; message: string; details?: Record<string, unknown> } }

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

export interface SearchValidateResponse {
  ok: boolean;
}

export interface Deduction { code: string; points: number; detail: string }
export interface ScoreResponse {
  manifest: { score: number; band: Band; deductions: Deduction[]; boundary_coverage_pct: number };
  checklist: (Deduction & { fix_hint: string })[];
}

export interface ProfileReport {
  summary: {
    duration_ms: number;
    cost_usd: number;
    tokens_in: number;
    tokens_out: number;
    span_count: number;
    model_count: number;
    tool_count: number;
    retrieval_count: number;
  };
  flame: ProfileSpan[];
  critical_path: {
    span_ids: string[];
    duration_ms: number;
    confidence: "low" | "medium" | "high" | string;
    caveats: string[];
    segments: { span_id: string; duration_ms: number; self_ms: number }[];
  };
  parallelism: {
    span_ids: string[];
    projected_saved_ms: number;
    confidence: "low" | "medium" | "high" | string;
    reason: string;
  }[];
  context_growth: {
    span_id: string;
    boundary_id: string;
    model: string;
    tokens_in: number;
    tokens_out: number;
    total_tokens: number;
    limit: number | null;
    near_limit: boolean;
  }[];
  cost_breakdown: {
    by_class: { key: string; cost_usd: number }[];
    by_boundary: { key: string; cost_usd: number }[];
  };
  meta: {
    algorithm_version: string;
    confidence: "low" | "medium" | "high" | string;
    caveats: string[];
    counters: Record<string, number>;
    truncation: Record<string, number>;
    caps: Record<string, number>;
  };
}

export interface ProfileSpan {
  span_id: string;
  parent_span_id: string | null;
  name: string;
  body_type: string;
  span_class: string;
  boundary_id: string;
  actor_id: string;
  depth: number;
  start_ms: number;
  end_ms: number | null;
  duration_ms: number;
  duration_source: "metrics" | "wall_time" | string;
  self_ms: number;
  cost_usd: number;
  tokens_in: number;
  tokens_out: number;
  status: string;
  effect: string;
}

export type HealthSeverity = "critical" | "warning" | "info";
export type HealthConfidence = "possible" | "likely" | "certain" | string;

export interface HealthEvidence {
  trace_id: string;
  span_id: string;
  field: string;
  value: unknown;
  comparison?: string;
}

export interface HealthExperimentTemplate {
  kind: string;
  label: string;
  payload: ReplayCreatePayload;
}

export interface HealthFinding {
  finding_id: string;
  rule_id: string;
  severity: HealthSeverity;
  confidence: HealthConfidence;
  title: string;
  verdict: string;
  mechanism: string;
  suggestion: string;
  affected_trace_count: number;
  affected_trace_pct: number;
  evidence_count: number;
  evidence: HealthEvidence[];
  experiment_template?: HealthExperimentTemplate;
}

export interface HealthReport {
  answer: string;
  summary: {
    finding_count: number;
    affected_trace_count: number;
    trace_count: number;
    critical: number;
    warning: number;
    info: number;
  };
  findings: HealthFinding[];
  meta: {
    rules_version: number;
    scope: string;
    trace_cap: number;
    truncated: boolean;
    caveats: string[];
    counters: Record<string, number>;
  };
}

export type RcaSeverity = "critical" | "warning" | "info";
export type RcaConfidence = "possible" | "likely" | "certain" | string;

export interface RcaEvidence {
  trace_id: string;
  span_id: string;
  field: string;
  value: unknown;
  comparison?: string;
}

export interface RcaFinding {
  rule_id: string;
  severity: RcaSeverity;
  confidence: RcaConfidence;
  question: string;
  title: string;
  verdict: string;
  mechanism: string;
  suggestion: string | null;
  evidence_count: number;
  evidence: RcaEvidence[];
}

export interface RcaReport {
  answer: string;
  summary: {
    trace_id: string;
    finding_count: number;
    critical: number;
    warning: number;
    info: number;
  };
  findings: RcaFinding[];
  meta: {
    algorithm_version: string;
    rules_version: number;
    question: string | null;
    event_count: number;
    cache_key_fields: string[];
    sort: {
      severity: Record<string, number>;
      confidence: Record<string, number>;
    };
    caveats: string[];
    caps: Record<string, number>;
  };
}

export interface ReplaySession {
  id: string;
  original_trace: string;
  overrides: string;
  mode: string;
  status: string;
  result_trace: string | null;
  cost_usd: number;
  error_code?: string | null;
  error_message?: string | null;
  provider_calls?: number;
  budget_projected_usd?: number;
  started_by: string | null;
  created_at: string;
  summary?: TraceSummary;
  divergences?: ReplayDivergence[];
}

export interface ReplayDivergence {
  kind: string;
  source_span?: string;
  boundary_id?: string;
  policy?: string;
  detail?: string;
  provider?: string;
  model?: string;
  replay_id?: string;
  result_trace?: string;
  trace_side?: "a" | "b";
  [key: string]: unknown;
}

export interface ReplayCreatePayload {
  trace_id: string;
  mode?: "trace";
  max_cost_usd?: number;
  overrides?: {
    model_calls?: Record<string, { model?: string; provider?: string }>;
    memory?: Record<string, unknown>;
    retrievals?: Record<string, unknown>;
    routers?: Record<string, unknown>;
  };
}

export type DiffChangeType = "text_diff" | "doc_set_diff" | "json_diff" | "numeric" | "value";

export interface DiffFieldChange {
  field: string;
  type: DiffChangeType;
  a?: unknown;
  b?: unknown;
  diff?: string;
  diff_truncated?: boolean;
  json_patch?: {
    ops: Record<string, unknown>[];
    truncated: boolean;
    ops_total: number;
    ops_inlined: number;
    ops_ref_only: number;
    ops_omitted?: number;
    bytes_used: number;
  };
  added_docs?: unknown[];
  removed_docs?: unknown[];
  score_changes?: Record<string, unknown>[];
}

export interface DiffSpan {
  kind: "matched" | "added" | "removed";
  a_span_id: string | null;
  b_span_id: string | null;
  a_event_ids: string[];
  b_event_ids: string[];
  changes: DiffFieldChange[];
}

export interface DiffReport {
  summary: {
    trace_a: string;
    trace_b: string;
    cost_usd: DeltaValue;
    duration_ms: DeltaValue;
    tokens: { in: DeltaValue; out: DeltaValue };
    status: { a: string | null; b: string | null };
    score: DeltaValue;
    models_changed: { span: string | null; a: unknown; b: unknown }[];
    spans: { matched: number; added: number; removed: number; changed: number };
  };
  spans: DiffSpan[];
  divergences: ReplayDivergence[];
  meta: {
    alignment_mode: "source_span" | "lcs";
    caps: Record<string, number>;
    truncation: Record<string, number>;
    full_payloads: string;
  };
}

export interface DeltaValue {
  a: number | null;
  b: number | null;
  delta: number | null;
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
