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
