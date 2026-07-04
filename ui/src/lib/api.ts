import type { Envelope, ScoreResponse, TlpEvent, TraceSummary } from "./api-types.ts";

export interface TraceDetail {
  summary: TraceSummary;
  events: TlpEvent[];
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal, headers: { Accept: "application/json" } });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const message =
      payload?.error?.message ?? `TraceLens API returned HTTP ${response.status}`;
    throw new Error(message);
  }
  return payload as T;
}

export function listTraces(project: string, signal?: AbortSignal): Promise<Envelope<TraceSummary[]>> {
  return getJson(`/api/v2/projects/${encodeURIComponent(project)}/traces?limit=100`, signal);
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

export function liveUrl(project: string): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/api/v2/projects/${encodeURIComponent(project)}/live`;
}
