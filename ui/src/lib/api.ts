import type {
  ApiError,
  DiffReport,
  Envelope,
  HealthFinding,
  HealthReport,
  ProfileReport,
  ReplayCreatePayload,
  ReplaySession,
  RcaReport,
  SearchValidateResponse,
  ScoreResponse,
  TlpEvent,
  TraceSummary,
} from "./api-types.ts";

export interface TraceDetail {
  summary: TraceSummary;
  events: TlpEvent[];
}

export class ApiRequestError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown> | null;

  constructor(message: string, code: string, status: number, details: Record<string, unknown> | null = null) {
    super(message);
    this.name = "ApiRequestError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal, headers: { Accept: "application/json" } });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw apiError(payload, response.status);
  }
  return payload as T;
}

async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    signal,
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw apiError(payload, response.status);
  }
  return payload as T;
}

function apiError(payload: unknown, status: number): ApiRequestError {
  const apiPayload = payload as Partial<ApiError> | null;
  const code = apiPayload?.error?.code ?? `HTTP-${status}`;
  const message = apiPayload?.error?.message ?? `TraceLens API returned HTTP ${status}`;
  const details = apiPayload?.error?.details ?? null;
  return new ApiRequestError(message, code, status, details);
}

export function listTraces(project: string, signal?: AbortSignal): Promise<Envelope<TraceSummary[]>> {
  return getJson(`/api/v2/projects/${encodeURIComponent(project)}/traces?limit=100`, signal);
}

export function searchTraces(
  project: string,
  tql: string,
  signal?: AbortSignal,
): Promise<Envelope<TraceSummary[]>> {
  return postJson(
    `/api/v2/projects/${encodeURIComponent(project)}/search`,
    { tql, limit: 100 },
    signal,
  );
}

export function validateSearch(
  project: string,
  tql: string,
  signal?: AbortSignal,
): Promise<Envelope<SearchValidateResponse>> {
  return postJson(
    `/api/v2/projects/${encodeURIComponent(project)}/search/validate`,
    { tql },
    signal,
  );
}

export function getTrace(
  project: string,
  traceId: string,
  signal?: AbortSignal,
): Promise<Envelope<TraceDetail>> {
  return getJson(
    `/api/v2/projects/${encodeURIComponent(project)}/traces/${encodeURIComponent(traceId)}`,
    signal,
  );
}

export function getScore(
  project: string,
  traceId: string,
  signal?: AbortSignal,
): Promise<Envelope<ScoreResponse>> {
  return getJson(
    `/api/v2/projects/${encodeURIComponent(project)}/traces/${encodeURIComponent(traceId)}/score`,
    signal,
  );
}

export function getProfile(
  project: string,
  traceId: string,
  signal?: AbortSignal,
): Promise<Envelope<ProfileReport>> {
  return getJson(
    `/api/v2/projects/${encodeURIComponent(project)}/traces/${encodeURIComponent(traceId)}/profile`,
    signal,
  );
}

export function runRca(
  project: string,
  traceId: string,
  question: string | null = null,
  signal?: AbortSignal,
): Promise<Envelope<RcaReport>> {
  return postJson(
    `/api/v2/projects/${encodeURIComponent(project)}/traces/${encodeURIComponent(traceId)}/rca`,
    { question },
    signal,
  );
}

export function getHealth(
  project: string,
  signal?: AbortSignal,
): Promise<Envelope<HealthReport>> {
  return getJson(`/api/v2/projects/${encodeURIComponent(project)}/health`, signal);
}

export function getHealthFinding(
  project: string,
  findingId: string,
  signal?: AbortSignal,
): Promise<Envelope<HealthFinding>> {
  return getJson(
    `/api/v2/projects/${encodeURIComponent(project)}/health/findings/${encodeURIComponent(findingId)}`,
    signal,
  );
}

export function listReplays(
  project: string,
  traceId?: string,
  signal?: AbortSignal,
): Promise<Envelope<ReplaySession[]>> {
  const params = traceId ? `?trace_id=${encodeURIComponent(traceId)}` : "";
  return getJson(`/api/v2/projects/${encodeURIComponent(project)}/replays${params}`, signal);
}

export function getReplay(
  project: string,
  replayId: string,
  signal?: AbortSignal,
): Promise<Envelope<ReplaySession>> {
  // S2.6 will poll detail rows for hosted-provider replay progress.
  return getJson(
    `/api/v2/projects/${encodeURIComponent(project)}/replays/${encodeURIComponent(replayId)}`,
    signal,
  );
}

export function createReplay(
  project: string,
  payload: ReplayCreatePayload,
  signal?: AbortSignal,
): Promise<Envelope<ReplaySession>> {
  return postJson(`/api/v2/projects/${encodeURIComponent(project)}/replays`, payload, signal);
}

export function createDiff(
  project: string,
  traceA: string,
  traceB: string,
  signal?: AbortSignal,
): Promise<Envelope<DiffReport>> {
  return postJson(
    `/api/v2/projects/${encodeURIComponent(project)}/diff`,
    { trace_a: traceA, trace_b: traceB },
    signal,
  );
}

export function liveUrl(project: string): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/api/v2/projects/${encodeURIComponent(project)}/live`;
}
