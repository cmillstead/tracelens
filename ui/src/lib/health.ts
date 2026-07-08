import type {
  HealthEvidence,
  HealthExperimentTemplate,
  HealthFinding,
  HealthReport,
  HealthSeverity,
  ReplayCreatePayload,
} from "./api-types.ts";
import { hasGlossaryEntry } from "./glossary.ts";
import { routeHref } from "./routing.ts";

export const REQUIRED_HEALTH_GLOSSARY_TERMS = [
  "severity",
  "confidence",
  "critical",
  "warning",
  "info",
  "evidence",
  "affected traces",
  "experiment draft",
  "replay gates",
];

export function severityLabel(severity: HealthSeverity): string {
  return severity === "critical" ? "Critical" : severity === "warning" ? "Warning" : "Info";
}

export function severityTone(severity: HealthSeverity): string {
  return severity === "critical" ? "blocked" : severity === "warning" ? "warning" : "ready";
}

export function healthAnswer(report: HealthReport | null): string {
  if (!report) return "Health has not loaded yet.";
  return report.answer || "No recurring issues in the analyzed non-replay traces.";
}

export function selectedHealthFinding(
  report: HealthReport | null,
  findingId: string | null,
): HealthFinding | null {
  if (!report || report.findings.length === 0) return null;
  return report.findings.find((finding) => finding.finding_id === findingId) ?? report.findings[0];
}

export function evidenceHref(project: string, evidence: HealthEvidence): string {
  return routeHref({
    project,
    lens: "traces",
    traceId: evidence.trace_id,
    spanId: evidence.span_id || null,
    searchQuery: null,
  });
}

export function draftFromHealthTemplate(
  template: HealthExperimentTemplate | undefined,
): ReplayCreatePayload | null {
  if (!template) return null;
  return template.payload;
}

export function healthGlossaryComplete(): boolean {
  return REQUIRED_HEALTH_GLOSSARY_TERMS.every((term) => hasGlossaryEntry(term));
}
