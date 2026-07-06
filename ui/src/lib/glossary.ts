export interface GlossaryEntry {
  label: string;
  description: string;
}

export const GLOSSARY: Record<string, GlossaryEntry> = {
  severity: {
    label: "Severity",
    description: "How much the finding can affect replay, debugging, or product behavior.",
  },
  confidence: {
    label: "Confidence",
    description: "How directly the recorded events prove the finding.",
  },
  critical: {
    label: "Critical",
    description: "A finding that can block trustworthy replay or hide important behavior.",
  },
  warning: {
    label: "Warning",
    description: "A finding that can degrade replay, diffs, cost, or debugging quality.",
  },
  info: {
    label: "Info",
    description: "A useful observation that may explain drift or cleanup opportunities.",
  },
  evidence: {
    label: "Evidence",
    description: "A bounded set of trace and span examples behind the finding.",
  },
  "affected traces": {
    label: "Affected traces",
    description: "Distinct non-replay traces in the analyzed window with evidence for the finding.",
  },
  "experiment draft": {
    label: "Experiment draft",
    description: "A replay payload prepared for review; it does not run until submitted.",
  },
  "replay gates": {
    label: "Replay gates",
    description: "Server checks that reject replays when a trace lacks enough capture evidence.",
  },
};

export function glossaryEntry(term: string): GlossaryEntry | null {
  return GLOSSARY[term.toLowerCase()] ?? null;
}

export function hasGlossaryEntry(term: string): boolean {
  return glossaryEntry(term) !== null;
}
