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
  certain: {
    label: "Certain",
    description: "The recorded events directly prove this finding.",
  },
  likely: {
    label: "Likely",
    description: "The recorded events strongly point to this finding, with some caveat.",
  },
  possible: {
    label: "Possible",
    description: "The recorded events suggest this finding but do not prove it alone.",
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
  sound: {
    label: "Sound",
    description: "Capture is complete enough for the strongest replay modes.",
  },
  partial: {
    label: "Partial",
    description: "Capture can support experiments, but state-sensitive edits may diverge.",
  },
  "experiment-only": {
    label: "Experiment-only",
    description: "Capture can support limited experiments but not sound replay.",
  },
  "observe capture": {
    label: "Observe capture",
    description: "The trace was observed without record fidelity, so replay features are blocked.",
  },
  deterministic: {
    label: "Deterministic",
    description: "The step should produce the same result from the same recorded input.",
  },
  nondeterministic: {
    label: "Nondeterministic",
    description: "The step can vary between runs even with the same input.",
  },
  pure: {
    label: "Pure",
    description: "The step does not read or write external state.",
  },
  read: {
    label: "Read",
    description: "The step reads external state but does not write it.",
  },
  write: {
    label: "Write",
    description: "The step writes external state and is never replayed live without explicit approval.",
  },
  external: {
    label: "External",
    description: "The step talks to a system outside TraceLens control.",
  },
  record: {
    label: "Record",
    description: "TraceLens captured replay-relevant values for this event.",
  },
  observe: {
    label: "Observe",
    description: "TraceLens captured visibility data but not enough content for replay.",
  },
  "capture incomplete": {
    label: "Capture incomplete",
    description: "Some captured data was unavailable or too large, so replay or diff may be incomplete.",
  },
  redactions: {
    label: "Redactions",
    description: "Sensitive fields were removed while preserving bounded metadata.",
  },
  digest: {
    label: "Digest",
    description: "A stable content fingerprint used for comparison without showing full content.",
  },
  "new sample": {
    label: "New sample",
    description: "A hosted model was re-executed, so its output is a new sample rather than a ledger replay.",
  },
  "ledger replay": {
    label: "Ledger replay",
    description: "Recorded boundary content was served back byte-for-byte from the replay ledger.",
  },
  "rca finding": {
    label: "RCA finding",
    description: "A deterministic explanation candidate derived from this trace's recorded events.",
  },
  "rca rule": {
    label: "RCA rule",
    description: "A deterministic rule that maps recorded evidence to a bounded finding.",
  },
};

export const REQUIRED_CHIP_TERMS = [
  "severity",
  "confidence",
  "sound",
  "partial",
  "experiment-only",
  "observe capture",
  "deterministic",
  "nondeterministic",
  "pure",
  "read",
  "write",
  "external",
  "record",
  "observe",
  "capture incomplete",
  "redactions",
  "digest",
  "certain",
  "likely",
  "possible",
  "new sample",
  "ledger replay",
  "rca finding",
  "rca rule",
] as const;

export function glossaryEntry(term: string): GlossaryEntry | null {
  return GLOSSARY[term.toLowerCase()] ?? null;
}

export function hasGlossaryEntry(term: string): boolean {
  return glossaryEntry(term) !== null;
}

export function requiredGlossaryComplete(): boolean {
  return REQUIRED_CHIP_TERMS.every((term) => hasGlossaryEntry(term));
}
