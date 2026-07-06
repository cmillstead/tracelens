import type {
  HealthEvidence,
  HealthFinding,
  HealthReport,
  ReplayCreatePayload,
} from "../lib/api-types.ts";
import {
  draftFromHealthTemplate,
  evidenceHref,
  healthAnswer,
  selectedHealthFinding,
  severityLabel,
  severityTone,
} from "../lib/health.ts";

interface HealthPanelProps {
  project: string;
  report: HealthReport | null;
  loading: boolean;
  error: Error | null;
  selectedFindingId: string | null;
  onSelectFinding: (findingId: string) => void;
  onSelectEvidence: (traceId: string, spanId: string | null) => void;
  onOpenExperimentDraft: (payload: ReplayCreatePayload) => void;
}

export function HealthPanel({
  project,
  report,
  loading,
  error,
  selectedFindingId,
  onSelectFinding,
  onSelectEvidence,
  onOpenExperimentDraft,
}: HealthPanelProps) {
  if (loading) return <div className="skeleton">Loading health...</div>;
  if (error) {
    return (
      <div className="error-panel">
        <strong>Could not load Health</strong>
        <span>{error.message}</span>
      </div>
    );
  }
  if (!report) {
    return (
      <section className="health-panel health-panel--empty">
        <strong>No Health report available</strong>
      </section>
    );
  }

  const selected = selectedHealthFinding(report, selectedFindingId);

  return (
    <section className="health-panel" aria-label="Health">
      <header className="health-header">
        <div>
          <p className="eyebrow">{project}</p>
          <h2>Health</h2>
        </div>
        <span>{report.summary.trace_count} non-replay traces</span>
      </header>

      <div className="health-answer">{healthAnswer(report)}</div>

      <div className="health-summary" aria-label="Health summary">
        <Metric label="Findings" value={String(report.summary.finding_count)} />
        <Metric label="Affected" value={String(report.summary.affected_trace_count)} />
        <Metric label="Critical" value={String(report.summary.critical)} />
        <Metric label="Warnings" value={String(report.summary.warning)} />
        <Metric label="Info" value={String(report.summary.info)} />
      </div>

      {report.meta.caveats.length > 0 ? (
        <div className="profile-caveats">
          {report.meta.caveats.map((caveat) => (
            <span key={caveat}>{caveat}</span>
          ))}
        </div>
      ) : null}

      <div className="health-grid">
        <section className="health-card health-findings">
          <header>
            <h3>Findings</h3>
            <span>{report.summary.finding_count}</span>
          </header>
          {report.findings.length === 0 ? (
            <p className="muted-copy">No recurring issues in this window.</p>
          ) : (
            report.findings.map((finding) => (
              <button
                key={finding.finding_id}
                type="button"
                className={finding.finding_id === selected?.finding_id ? "active" : ""}
                onClick={() => onSelectFinding(finding.finding_id)}
              >
                <span className={`gate-chip gate-chip--${severityTone(finding.severity)}`}>
                  {severityLabel(finding.severity)}
                </span>
                <strong>{finding.title}</strong>
                <span>{finding.verdict}</span>
                <small>
                  {finding.affected_trace_count} traces · {finding.confidence}
                </small>
              </button>
            ))
          )}
        </section>

        <FindingDetail
          finding={selected}
          project={project}
          onSelectEvidence={onSelectEvidence}
          onOpenExperimentDraft={onOpenExperimentDraft}
        />
      </div>
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <span>
      <strong>{value}</strong>
      <small>{label}</small>
    </span>
  );
}

function FindingDetail({
  finding,
  project,
  onSelectEvidence,
  onOpenExperimentDraft,
}: {
  finding: HealthFinding | null;
  project: string;
  onSelectEvidence: (traceId: string, spanId: string | null) => void;
  onOpenExperimentDraft: (payload: ReplayCreatePayload) => void;
}) {
  if (!finding) {
    return (
      <section className="health-card health-detail">
        <header>
          <h3>Detail</h3>
        </header>
        <p className="muted-copy">Select a finding to inspect evidence.</p>
      </section>
    );
  }
  const draft = draftFromHealthTemplate(finding.experiment_template);
  return (
    <section className="health-card health-detail">
      <header>
        <div>
          <h3>{finding.title}</h3>
          <span>{finding.rule_id}</span>
        </div>
        <span className={`gate-chip gate-chip--${severityTone(finding.severity)}`}>
          {severityLabel(finding.severity)}
        </span>
      </header>
      <p>{finding.verdict}</p>
      <dl className="health-detail__facts">
        <div>
          <dt>Confidence</dt>
          <dd>{finding.confidence}</dd>
        </div>
        <div>
          <dt>Affected traces</dt>
          <dd>
            {finding.affected_trace_count} ({Math.round(finding.affected_trace_pct)}%)
          </dd>
        </div>
        <div>
          <dt>Mechanism</dt>
          <dd>{finding.mechanism}</dd>
        </div>
      </dl>
      <div className="health-next-step">
        <strong>Next step</strong>
        <span>{finding.suggestion}</span>
        {draft ? (
          <button type="button" className="primary-action" onClick={() => onOpenExperimentDraft(draft)}>
            {finding.experiment_template?.label ?? "Open as experiment"}
          </button>
        ) : null}
      </div>
      <EvidenceList
        project={project}
        finding={finding}
        onSelectEvidence={onSelectEvidence}
      />
    </section>
  );
}

function EvidenceList({
  project,
  finding,
  onSelectEvidence,
}: {
  project: string;
  finding: HealthFinding;
  onSelectEvidence: (traceId: string, spanId: string | null) => void;
}) {
  return (
    <div className="health-evidence">
      <header>
        <h4>Evidence</h4>
        <span>
          {finding.evidence.length} of {finding.evidence_count}
        </span>
      </header>
      {finding.evidence.map((evidence) => (
        <EvidenceRow
          key={`${evidence.trace_id}:${evidence.span_id}:${evidence.field}`}
          project={project}
          evidence={evidence}
          onSelectEvidence={onSelectEvidence}
        />
      ))}
    </div>
  );
}

function EvidenceRow({
  project,
  evidence,
  onSelectEvidence,
}: {
  project: string;
  evidence: HealthEvidence;
  onSelectEvidence: (traceId: string, spanId: string | null) => void;
}) {
  return (
    <a
      href={evidenceHref(project, evidence)}
      onClick={(event) => {
        event.preventDefault();
        onSelectEvidence(evidence.trace_id, evidence.span_id || null);
      }}
    >
      <strong>{evidence.field}</strong>
      <span>{evidence.trace_id}</span>
      <code>{formatEvidenceValue(evidence.value)}</code>
      {evidence.comparison ? <small>{evidence.comparison}</small> : null}
    </a>
  );
}

function formatEvidenceValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "";
  return JSON.stringify(value);
}
