import type { RcaFinding, RcaReport } from "./api-types.ts";
import { hasGlossaryEntry } from "./glossary.ts";

export const REQUIRED_RCA_GLOSSARY_TERMS = [
  "severity",
  "confidence",
  "certain",
  "likely",
  "possible",
  "evidence",
  "rca finding",
  "rca rule",
] as const;

export function rcaAnswer(report: RcaReport | null): string | null {
  if (!report || report.findings.length === 0) return null;
  return report.answer || `Likely cause: ${report.findings[0].verdict}`;
}

export function rcaFindingsForSpan(
  report: RcaReport | null,
  spanId: string | null,
  isRootSpan: boolean,
): RcaFinding[] {
  if (!report) return [];
  if (!spanId || isRootSpan) return report.findings;
  return report.findings.filter((finding) =>
    finding.evidence.some((evidence) => evidence.span_id === spanId),
  );
}

export function rcaGlossaryComplete(): boolean {
  return REQUIRED_RCA_GLOSSARY_TERMS.every((term) => hasGlossaryEntry(term));
}

export function findingTone(severity: string): string {
  return severity === "critical" ? "blocked" : severity === "warning" ? "warning" : "ready";
}
