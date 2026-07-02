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

/** proto3-JSON event envelope (lowerCamelCase per proto3 JSON mapping). */
export interface TlpEvent {
  eventId: string; traceId: string; spanId: string; parentSpanId?: string;
  actorId: string; projectId: string; sessionId?: string;
  wallTime: string; lamport: string; seq: string;   // uint64 -> string in proto3-JSON
  phase: "POINT" | "START" | "END";
  determinism: string; effect: string; captureMode: "OBSERVE" | "RECORD";
  attributes?: Record<string, { s?: string; n?: number; b?: boolean }>;
  replay?: { replayOf?: string; sourceSpan?: string; servedFromLedger?: boolean };
  // exactly one body key is present (proto oneof):
  [body: string]: unknown;
}

export const SPAN_CLASS_OF_BODY: Record<string, string> = {
  workflowStart: "step", workflowEnd: "step",
  modelRequest: "model", modelResponse: "model", modelStreamChunk: "model",
  toolStart: "tool", toolEnd: "tool",
  retrievalStart: "retrieval", retrievalEnd: "retrieval",
  memoryOp: "memory", stateChange: "state", cacheOp: "cache",
  router: "router", validation: "validation",
  clockRead: "state", randomDraw: "state", uuidGen: "state", envRead: "state",
  inputAwait: "input", input: "input",
  stepStart: "step", stepEnd: "step",
  error: "error", log: "step", sync: "state",
  checkpoint: "state", registerBoundary: "state", uninstrumentedIo: "error",
  rawBody: "step",
};
