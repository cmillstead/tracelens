import { useMemo, useState } from "react";

import type { RcaReport, TlpEvent, TraceSummary } from "../lib/api-types.ts";
import {
  chatMessagesFromPayload,
  collectProvenanceRefs,
  decodeValuePayload,
  documentsFromPayload,
  type DecodedPayload,
} from "../lib/payload.ts";
import { bodyCaseOf } from "../lib/trace-model.ts";
import type { Span } from "../lib/trace-model.ts";
import { glossaryEntry } from "../lib/glossary.ts";
import { findingTone, rcaFindingsForSpan } from "../lib/rca.ts";

interface InspectorProps {
  trace: TraceSummary | null;
  events: TlpEvent[];
  selectedSpan: Span | null;
  rcaReport?: RcaReport | null;
  rcaLoading?: boolean;
  rcaError?: unknown;
  onSelectSpan?: (spanId: string) => void;
}

type InspectorTab = "overview" | "input" | "output" | "raw" | "provenance" | "rca";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "input", label: "Input" },
  { id: "output", label: "Output" },
  { id: "raw", label: "Raw" },
  { id: "provenance", label: "Provenance" },
  { id: "rca", label: "RCA" },
] satisfies { id: InspectorTab; label: string }[];

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function bodyOf(event: TlpEvent | undefined): unknown {
  if (!event) return null;
  return event[bodyCaseOf(event)];
}

function valueAt(body: unknown, path: "input" | "output"): unknown {
  if (!body || typeof body !== "object") return null;
  const record = body as { call?: { input?: unknown }; result?: { output?: unknown } };
  return path === "input" ? record.call?.input ?? null : record.result?.output ?? null;
}

function JsonBlock({ value }: { value: unknown }) {
  return <pre className="json-block">{JSON.stringify(value ?? null, null, 2)}</pre>;
}

function valueLabel(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  return JSON.stringify(value, null, 2);
}

function errorLabel(error: unknown): string {
  return error instanceof Error ? error.message : "RCA unavailable for this trace.";
}

function ValueMeta({ decoded }: { decoded: DecodedPayload }) {
  const meta = decoded.meta;
  if (!meta) return null;
  return (
    <div className="payload-meta">
      {meta.mediaType ? <span>{meta.mediaType}</span> : null}
      {meta.sizeBytes !== null ? <span>{meta.sizeBytes} bytes</span> : null}
      {meta.captureIncomplete ? <GlossaryChip term="capture incomplete" /> : null}
      {meta.redactions.length > 0 ? <GlossaryChip term="redactions" label={`${meta.redactions.length} redactions`} /> : null}
      {meta.digest ? <GlossaryChip term="digest" label={`sha256:${meta.digest.slice(0, 10)}`} /> : null}
    </div>
  );
}

function chipTerm(value: string | undefined): string {
  return (value ?? "").toLowerCase().replace(/_/g, "-");
}

function GlossaryChip({ term, label }: { term: string; label?: string }) {
  const entry = glossaryEntry(term);
  if (!entry) return <span>{label ?? term}</span>;
  return (
    <span className="glossary-chip" title={entry?.description ?? term}>
      {label ?? entry?.label ?? term}
    </span>
  );
}

function ChatPayload({ decoded }: { decoded: DecodedPayload }) {
  const messages = chatMessagesFromPayload(decoded.payload);
  if (!messages) return null;
  return (
    <div className="chat-payload">
      {messages.map((message, index) => {
        const record = isRecord(message) ? message : {};
        const rawRole = typeof record.role === "string" ? record.role : "message";
        const role = ["system", "user", "assistant", "tool"].includes(rawRole) ? rawRole : "message";
        return (
          <article key={index} className={`chat-message chat-message--${role}`}>
            <strong>{role}</strong>
            <p>{valueLabel(record.content)}</p>
            {"tool_calls" in record || "toolCalls" in record ? (
              <JsonBlock value={record.tool_calls ?? record.toolCalls} />
            ) : null}
          </article>
        );
      })}
    </div>
  );
}

function DocumentPayload({ decoded }: { decoded: DecodedPayload }) {
  const docs = documentsFromPayload(decoded.payload);
  if (!docs) return null;
  return (
    <div className="doc-payload">
      {docs.map((doc, index) => {
        const record = isRecord(doc) ? doc : {};
        const score = typeof record.score === "number" ? record.score : typeof record.rerank_score === "number" ? record.rerank_score : null;
        const title =
          typeof record.doc_id === "string"
            ? record.doc_id
            : typeof record.source_uri === "string"
              ? record.source_uri
              : `document ${index + 1}`;
        const content = "content" in record ? record.content : "text" in record ? record.text : record.metadata;
        const decodedContent = decodeValuePayload(content);
        const percent = score === null ? 0 : Math.max(0, Math.min(100, score <= 1 ? score * 100 : score));
        return (
          <article key={index} className="doc-row">
            <header>
              <strong>{title}</strong>
              {score === null ? null : <span>{score.toFixed(3)}</span>}
            </header>
            {score === null ? null : (
              <div className="doc-row__score" aria-hidden="true">
                <span style={{ width: `${percent}%` }} />
              </div>
            )}
            <JsonBlock value={decodedContent.payload} />
          </article>
        );
      })}
    </div>
  );
}

function PayloadViewer({ value }: { value: unknown }) {
  const decoded = decodeValuePayload(value);
  if (decoded.kind === "empty") {
    return <p className="inspector-empty">No captured value on this event.</p>;
  }
  return (
    <div className="payload-viewer">
      <ValueMeta decoded={decoded} />
      {decoded.kind === "chat" ? (
        <ChatPayload decoded={decoded} />
      ) : decoded.kind === "documents" ? (
        <DocumentPayload decoded={decoded} />
      ) : decoded.kind === "blob" && decoded.payload === null ? (
        <p className="inspector-empty">Captured as CAS or digest-only metadata; no inline preview is available.</p>
      ) : (
        <JsonBlock value={decoded.payload} />
      )}
    </div>
  );
}

export function Inspector({
  trace,
  events,
  selectedSpan,
  rcaReport = null,
  rcaLoading = false,
  rcaError = null,
  onSelectSpan,
}: InspectorProps) {
  const [tab, setTab] = useState<InspectorTab>("overview");
  const spanEvents = useMemo(
    () => (selectedSpan ? events.filter((event) => event.span_id === selectedSpan.spanId) : []),
    [events, selectedSpan],
  );
  const startEvent = spanEvents.find((event) => event.phase === "START") ?? spanEvents[0];
  const endEvent = spanEvents.find((event) => event.phase === "END");
  const startBody = bodyOf(startEvent);
  const endBody = bodyOf(endEvent);
  const provenance = useMemo(() => collectProvenanceRefs(spanEvents), [spanEvents]);
  const rcaFindings = useMemo(
    () => rcaFindingsForSpan(rcaReport, selectedSpan?.spanId ?? null, (selectedSpan?.depth ?? 0) === 0),
    [rcaReport, selectedSpan],
  );

  return (
    <aside className="inspector" aria-label="Inspector">
      <header>
        <span>Inspector</span>
        <strong>{selectedSpan?.name ?? trace?.workflow_name ?? "No span selected"}</strong>
      </header>
      <nav className="inspector-tabs" aria-label="Inspector tabs">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={tab === item.id ? "active" : ""}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>
      {tab === "overview" ? (
        <section>
          <h3>Overview</h3>
          <dl>
            <dt>Trace</dt>
            <dd>{trace?.trace_id ?? "--"}</dd>
            <dt>Span</dt>
            <dd>{selectedSpan?.spanId ?? "--"}</dd>
            <dt>Class</dt>
            <dd>{selectedSpan?.cls ?? "--"}</dd>
            <dt>Actor</dt>
            <dd>{selectedSpan?.actorId ?? "--"}</dd>
            <dt>Events</dt>
            <dd>{spanEvents.length}</dd>
            <dt>Determinism</dt>
            <dd><GlossaryChip term={chipTerm(startEvent?.determinism ?? endEvent?.determinism)} label={startEvent?.determinism ?? endEvent?.determinism ?? "--"} /></dd>
            <dt>Effect</dt>
            <dd><GlossaryChip term={chipTerm(startEvent?.effect ?? endEvent?.effect)} label={startEvent?.effect ?? endEvent?.effect ?? "--"} /></dd>
            <dt>Capture</dt>
            <dd><GlossaryChip term={chipTerm(startEvent?.capture_mode ?? endEvent?.capture_mode)} label={startEvent?.capture_mode ?? endEvent?.capture_mode ?? "--"} /></dd>
          </dl>
        </section>
      ) : null}
      {tab === "input" ? (
        <section>
          <h3>Input</h3>
          <PayloadViewer value={valueAt(startBody, "input")} />
        </section>
      ) : null}
      {tab === "output" ? (
        <section>
          <h3>Output</h3>
          <PayloadViewer value={valueAt(endBody, "output")} />
        </section>
      ) : null}
      {tab === "raw" ? (
        <section>
          <h3>Raw</h3>
          <JsonBlock value={spanEvents.length ? spanEvents : events.slice(0, 1)} />
        </section>
      ) : null}
      {tab === "provenance" ? (
        <section>
          <h3>Provenance</h3>
          {provenance.length === 0 ? (
            <p className="inspector-empty">No derived_from refs on this span.</p>
          ) : (
            <div className="provenance-list">
              {provenance.map((ref, index) => (
                <article key={`${ref.event_id}:${ref.field_path}:${index}`}>
                  <strong>{ref.transform}</strong>
                  <span>{ref.path}</span>
                  <code>{ref.event_id}</code>
                  <small>
                    {ref.kind} · {ref.field_path}
                    {ref.detail ? ` · ${ref.detail}` : ""}
                  </small>
                </article>
              ))}
            </div>
          )}
        </section>
      ) : null}
      {tab === "rca" ? (
        <section>
          <h3>RCA</h3>
          {rcaLoading ? (
            <p className="inspector-empty">Loading RCA findings...</p>
          ) : rcaError ? (
            <p className="inspector-empty">{errorLabel(rcaError)}</p>
          ) : !trace?.score && trace?.score !== 0 ? (
            <p className="inspector-empty">Trace still running; RCA becomes stable after finalization.</p>
          ) : rcaFindings.length === 0 ? (
            <p className="inspector-empty">No RCA findings touch this span.</p>
          ) : (
            <div className="rca-list">
              {rcaFindings.map((finding) => (
                <article key={`${finding.rule_id}:${finding.evidence[0]?.span_id ?? "trace"}`}>
                  <header>
                    <strong>{finding.title || finding.rule_id}</strong>
                    <span className={`gate-chip gate-chip--${findingTone(finding.severity)}`}>
                      {finding.severity}
                    </span>
                  </header>
                  <p>{finding.verdict}</p>
                  <small>
                    <GlossaryChip term="confidence" label={finding.confidence} /> ·{" "}
                    <GlossaryChip term="rca rule" label={finding.rule_id} />
                  </small>
                  {finding.mechanism ? <p className="rca-mechanism">{finding.mechanism}</p> : null}
                  {finding.suggestion ? <p className="rca-suggestion">{finding.suggestion}</p> : null}
                  <div className="rca-evidence">
                    {finding.evidence.map((evidence, index) => (
                      <button
                        key={`${finding.rule_id}:${evidence.span_id}:${evidence.field}:${index}`}
                        type="button"
                        onClick={() => evidence.span_id && onSelectSpan?.(evidence.span_id)}
                        disabled={!evidence.span_id}
                      >
                        <span>{evidence.field}</span>
                        <code>{evidence.span_id || "trace"}</code>
                        <small>
                          {valueLabel(evidence.value)}
                          {evidence.comparison ? ` · ${evidence.comparison}` : ""}
                        </small>
                      </button>
                    ))}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      ) : null}
    </aside>
  );
}
