import type { TraceStatus, TraceSummary } from "./api-types.ts";

export interface TraceListStats {
  count: number;
  errorCount: number;
  errorRatePct: number;
  p95DurationMs: number | null;
  totalCostUsd: number;
  worstCostUsd: number | null;
}

const ERROR_STATUSES = new Set<TraceStatus>(["ERROR", "TIMEOUT", "CANCELLED"]);
const IGNORE_TERMS = new Set(["and", "or"]);
const QUERY_TOKEN = /[a-z_]+[:=]"[^"]*"|"[^"]*"|\S+/g;

function stripOuterQuotes(value: string): string {
  return value.startsWith("\"") && value.endsWith("\"") ? value.slice(1, -1) : value;
}

function normalizeTerm(term: string): string {
  const match = term.match(/^([a-z_]+)([:=])(.+)$/);
  if (!match) return stripOuterQuotes(term);
  const [, field, operator, value] = match;
  return `${field}${operator}${stripOuterQuotes(value)}`;
}

function normalizeQuery(query: string): string[] {
  const normalized = query
    .trim()
    .toLowerCase()
    .replace(/\b([a-z_]+)\s+contains\s+("[^"]+"|\S+)/g, "$1:$2")
    .replace(/\s*([:=])\s*/g, "$1");
  return (normalized.match(QUERY_TOKEN) ?? [])
    .map(normalizeTerm)
    .filter((term) => term.length > 0 && !IGNORE_TERMS.has(term));
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function fieldValues(trace: TraceSummary, field: string): string[] {
  switch (field) {
    case "workflow":
    case "workflow_name":
    case "name":
      return [text(trace.workflow_name)];
    case "trace":
    case "trace_id":
    case "id":
      return [text(trace.trace_id)];
    case "status":
      return [text(trace.status)];
    case "band":
      return [text(trace.band)];
    case "model":
    case "models":
    case "model_set":
      return stringArray(trace.model_set);
    case "tag":
    case "tags":
      return stringArray(trace.tags);
    case "env":
      return [text(trace.env)];
    case "session":
    case "session_id":
      return [text(trace.session_id)];
    case "capture_mode":
    case "mode":
      return [text(trace.capture_mode)];
    default:
      return [];
  }
}

function searchableValues(trace: TraceSummary): string[] {
  return [
    text(trace.trace_id),
    text(trace.workflow_name),
    text(trace.status),
    text(trace.band),
    text(trace.env),
    text(trace.session_id),
    text(trace.capture_mode),
    ...stringArray(trace.model_set),
    ...stringArray(trace.tags),
  ];
}

function matchesTerm(trace: TraceSummary, term: string): boolean {
  const match = term.match(/^([a-z_]+)(?::|=)(.+)$/);
  if (match) {
    const [, field, value] = match;
    const values = fieldValues(trace, field);
    return values.length > 0 && values.some((item) => item.toLowerCase().includes(value));
  }
  return searchableValues(trace).some((item) => item.toLowerCase().includes(term));
}

export function filterTraceSummaries(traces: TraceSummary[], query: string): TraceSummary[] {
  const terms = normalizeQuery(query);
  if (terms.length === 0) return traces;
  return traces.filter((trace) => terms.every((term) => matchesTerm(trace, term)));
}

function percentile(values: number[], p: number): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil((p / 100) * sorted.length) - 1));
  return sorted[index];
}

export function summarizeTraceSummaries(traces: TraceSummary[]): TraceListStats {
  const durations = traces
    .map((trace) => trace.duration_ms)
    .filter((value) => Number.isFinite(value) && value >= 0);
  const errorCount = traces.filter((trace) => ERROR_STATUSES.has(trace.status) || trace.error_count > 0).length;
  return {
    count: traces.length,
    errorCount,
    errorRatePct: traces.length === 0 ? 0 : (errorCount / traces.length) * 100,
    p95DurationMs: percentile(durations, 95),
    totalCostUsd: traces.reduce((sum, trace) => sum + (Number.isFinite(trace.cost_usd) ? trace.cost_usd : 0), 0),
    worstCostUsd: traces.reduce<number | null>((max, trace) => {
      if (!Number.isFinite(trace.cost_usd)) return max;
      return max === null ? trace.cost_usd : Math.max(max, trace.cost_usd);
    }, null),
  };
}

export interface SearchPreset {
  label: string;
  tql: string;
}

export const SEARCH_PRESETS: SearchPreset[] = [
  { label: "Failures", tql: "status = failure" },
  { label: "Slow >5s", tql: "duration_ms > 5s" },
  { label: "Expensive >$1", tql: "cost_usd > $1" },
  { label: "Model switches", tql: "model_count > 1" },
  { label: "Failed validations", tql: "has(validation, passed = false)" },
  { label: "Retrieval empty", tql: "has(retrieval, post_filter_count = 0)" },
  { label: "Replay-ready failures", tql: 'status = failure and score >= 90 and band = "sound"' },
  {
    label: "Hallucination candidates",
    tql: 'tag = "hallucination_candidate" or has(validation, validator = "llm_judge" and passed = false)',
  },
];

function formatCost(value: number | null | undefined): string {
  if (!value) return "$0";
  return value < 0.01 ? `$${value.toFixed(4)}` : `$${value.toFixed(2)}`;
}

export function searchAnswer(stats: TraceListStats, activeQuery: string, hasMore = false): string {
  if (!activeQuery.trim()) {
    return `${stats.count} traces shown - ${stats.errorCount} failed, worst cost ${formatCost(stats.worstCostUsd)}.`;
  }
  if (hasMore) {
    return `Showing first ${stats.count} matches - ${stats.errorCount} failed on this page.`;
  }
  return `${stats.count} traces match - ${stats.errorCount} failed, worst cost ${formatCost(stats.worstCostUsd)}.`;
}
