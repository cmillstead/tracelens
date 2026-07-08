import type { ProfileReport } from "../lib/api-types.ts";
import {
  flameWidthPct,
  formatMs,
  formatTokens,
  formatUsd,
  profileAnswer,
  profileMetricContext,
  spanLabel,
} from "../lib/profile.ts";

interface ProfilerPanelProps {
  report: ProfileReport | null;
  loading: boolean;
  error: Error | null;
  selectedSpanId: string | null;
  onSelectSpan: (spanId: string) => void;
}

export function ProfilerPanel({
  report,
  loading,
  error,
  selectedSpanId,
  onSelectSpan,
}: ProfilerPanelProps) {
  if (loading) return <div className="skeleton">Loading profile...</div>;
  if (error) {
    return (
      <div className="error-panel">
        <strong>Could not load profile</strong>
        <span>{error.message}</span>
      </div>
    );
  }
  if (!report) {
    return (
      <section className="profiler-panel profiler-panel--empty">
        <strong>No profile available</strong>
      </section>
    );
  }

  return (
    <section className="profiler-panel" aria-label="Profiler">
      <p className="answer-strip">{profileAnswer(report)}</p>
      <div className="profile-summary" aria-label="Profile summary">
        <Metric label="Duration" value={formatMs(report.summary.duration_ms)} context={profileMetricContext(report, "duration")} />
        <Metric label="Cost" value={formatUsd(report.summary.cost_usd)} context={profileMetricContext(report, "cost")} />
        <Metric label="Tokens" value={formatTokens(report.summary.tokens_in + report.summary.tokens_out)} context={profileMetricContext(report, "tokens")} />
        <Metric label="Spans" value={String(report.summary.span_count)} context={profileMetricContext(report, "spans")} />
        <Metric label="Models" value={String(report.summary.model_count)} context={profileMetricContext(report, "models")} />
      </div>

      {report.meta.caveats.length > 0 ? (
        <div className="profile-caveats">
          {report.meta.caveats.map((caveat) => (
            <span key={caveat}>{caveat}</span>
          ))}
        </div>
      ) : null}

      <div className="profile-grid">
        <section className="profile-section profile-section--wide">
          <header>
            <h2>Flame</h2>
            <span>{report.meta.confidence} confidence</span>
          </header>
          <div className="profile-flame">
            {report.flame.map((span) => (
              <button
                key={span.span_id}
                type="button"
                className={`profile-flame-row${span.span_id === selectedSpanId ? " active" : ""}`}
                onClick={() => onSelectSpan(span.span_id)}
              >
                <span className={`span-dot span-dot--${span.span_class}`} />
                <span className="profile-flame-row__name" style={{ paddingLeft: `${span.depth * 14}px` }}>
                  {span.name}
                </span>
                <span className="profile-bar" aria-hidden="true">
                  <span style={{ width: `${flameWidthPct(span, report)}%` }} />
                </span>
                <span>{formatMs(span.duration_ms)}</span>
                <span>{formatMs(span.self_ms)}</span>
                <span>{formatUsd(span.cost_usd)}</span>
                <span>{formatTokens(span.tokens_in + span.tokens_out)}</span>
              </button>
            ))}
          </div>
        </section>

        <section className="profile-section">
          <header>
            <h2>Observed Critical Path</h2>
            <span>{formatMs(report.critical_path.duration_ms)}</span>
          </header>
          <div className="profile-stack">
            {report.critical_path.segments.map((segment) => (
              <button
                key={segment.span_id}
                type="button"
                className={segment.span_id === selectedSpanId ? "active" : ""}
                onClick={() => onSelectSpan(segment.span_id)}
              >
                <strong>{spanLabel(report, segment.span_id)}</strong>
                <span>{formatMs(segment.duration_ms)}</span>
              </button>
            ))}
          </div>
          {report.critical_path.caveats.length > 0 ? (
            <p className="muted-copy">{report.critical_path.caveats.join("; ")}</p>
          ) : null}
        </section>

        <section className="profile-section">
          <header>
            <h2>Context Growth</h2>
            <span>
              {report.meta.truncation.context_growth
                ? `+${report.meta.truncation.context_growth} truncated`
                : `${report.context_growth.length} calls`}
            </span>
          </header>
          <div className="profile-stack">
            {report.context_growth.length === 0 ? (
              <p className="muted-copy">No model calls.</p>
            ) : (
              report.context_growth.map((item) => (
                <button
                  key={item.span_id}
                  type="button"
                  className={item.span_id === selectedSpanId ? "active" : ""}
                  onClick={() => onSelectSpan(item.span_id)}
                >
                  <strong>{spanLabel(report, item.span_id)}</strong>
                  <span>{formatTokens(item.total_tokens)}</span>
                </button>
              ))
            )}
          </div>
        </section>

        <section className="profile-section">
          <header>
            <h2>Cost</h2>
            <span>{formatUsd(report.summary.cost_usd)}</span>
          </header>
          <Breakdown rows={report.cost_breakdown.by_class} />
        </section>

        <section className="profile-section profile-section--wide">
          <header>
            <h2>Parallelism Candidates</h2>
            <span>{report.parallelism.length}</span>
          </header>
          <div className="profile-candidates">
            {report.parallelism.length === 0 ? (
              <p className="muted-copy">No candidates.</p>
            ) : (
              report.parallelism.map((candidate) => (
                <article
                  key={candidate.span_ids.join(":")}
                  className="profile-candidate"
                >
                  <strong>{candidate.span_ids.map((id) => spanLabel(report, id)).join(" -> ")}</strong>
                  <span>{formatMs(candidate.projected_saved_ms)}</span>
                  <small>{candidate.reason}</small>
                  <div className="candidate-actions">
                    {candidate.span_ids.slice(0, 2).map((spanId, index) => (
                      <button key={spanId} type="button" onClick={() => onSelectSpan(spanId)}>
                        View {index === 0 ? "first" : "second"} span
                      </button>
                    ))}
                  </div>
                </article>
              ))
            )}
          </div>
        </section>
      </div>
    </section>
  );
}

function Metric({ label, value, context }: { label: string; value: string; context: string }) {
  return (
    <span>
      <strong>{value}</strong>
      <small>{label}</small>
      <em>{context}</em>
    </span>
  );
}

function Breakdown({ rows }: { rows: { key: string; cost_usd: number }[] }) {
  if (rows.length === 0) return <p className="muted-copy">No recorded cost.</p>;
  const max = Math.max(...rows.map((row) => row.cost_usd), 0.000001);
  return (
    <div className="profile-breakdown">
      {rows.map((row) => (
        <span key={row.key}>
          <strong>{row.key}</strong>
          <span className="profile-bar" aria-hidden="true">
            <span style={{ width: `${Math.max(2, (row.cost_usd / max) * 100)}%` }} />
          </span>
          <small>{formatUsd(row.cost_usd)}</small>
        </span>
      ))}
    </div>
  );
}
