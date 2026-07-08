import type { ProfileReport, ProfileSpan } from "./api-types.ts";

export function formatMs(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "--";
  return value < 1000 ? `${Math.round(value)}ms` : `${(value / 1000).toFixed(2)}s`;
}

export function formatUsd(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value) || value === 0) return "$0";
  return value < 0.01 ? `$${value.toFixed(4)}` : `$${value.toFixed(2)}`;
}

export function formatTokens(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "--";
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(Math.round(value));
}

export function selectedProfileSpan(
  report: ProfileReport | null,
  spanId: string | null,
): ProfileSpan | null {
  if (!report || report.flame.length === 0) return null;
  return report.flame.find((span) => span.span_id === spanId) ?? report.flame[0] ?? null;
}

export function flameWidthPct(span: ProfileSpan, report: ProfileReport): number {
  const total = Math.max(1, report.summary.duration_ms);
  return Math.max(2, Math.min(100, (span.duration_ms / total) * 100));
}

export function spanLabel(report: ProfileReport | null, spanId: string): string {
  const span = report?.flame.find((item) => item.span_id === spanId);
  return span?.name || spanId;
}

export function profileAnswer(report: ProfileReport | null): string {
  if (!report) return "Profile will appear after the trace loads.";
  const total = Math.max(1, report.summary.duration_ms);
  const top = [...report.flame].sort((a, b) => b.duration_ms - a.duration_ms)[0] ?? null;
  if (top) {
    const pct = Math.round((top.duration_ms / total) * 100);
    return `${pct}% of this run's time went to ${top.name}.`;
  }
  return `This run recorded ${report.summary.span_count} spans with no timed work.`;
}

export function profileMetricContext(report: ProfileReport, metric: "duration" | "cost" | "tokens" | "spans" | "models"): string {
  if (metric === "duration") {
    const pct = Math.round((report.critical_path.duration_ms / Math.max(1, report.summary.duration_ms)) * 100);
    return `${pct}% in observed critical path`;
  }
  if (metric === "cost") {
    const top = report.cost_breakdown.by_class[0];
    if (!top || report.summary.cost_usd <= 0) return "no recorded model cost";
    return `${Math.round((top.cost_usd / report.summary.cost_usd) * 100)}% from ${top.key}`;
  }
  if (metric === "tokens") {
    return `${report.summary.tokens_in} in / ${report.summary.tokens_out} out`;
  }
  if (metric === "spans") {
    const boundarySpans = report.summary.model_count + report.summary.tool_count + report.summary.retrieval_count;
    return `${boundarySpans} boundary ${boundarySpans === 1 ? "span" : "spans"}`;
  }
  return report.summary.model_count === 1 ? "one model call" : `${report.summary.model_count} model calls`;
}
