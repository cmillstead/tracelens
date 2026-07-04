import type { TlpEvent, TraceSummary } from "../lib/api-types.ts";
import { bodyCaseOf } from "../lib/trace-model.ts";
import type { Span } from "../lib/trace-model.ts";

interface InspectorProps {
  trace: TraceSummary | null;
  events: TlpEvent[];
  selectedSpan: Span | null;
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

export function Inspector({ trace, events, selectedSpan }: InspectorProps) {
  const spanEvents = selectedSpan ? events.filter((event) => event.span_id === selectedSpan.spanId) : [];
  const startEvent = spanEvents.find((event) => event.phase === "START") ?? spanEvents[0];
  const endEvent = spanEvents.find((event) => event.phase === "END");
  const startBody = bodyOf(startEvent);
  const endBody = bodyOf(endEvent);

  return (
    <aside className="inspector" aria-label="Inspector">
      <header>
        <span>Inspector</span>
        <strong>{selectedSpan?.name ?? trace?.workflow_name ?? "No span selected"}</strong>
      </header>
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
        </dl>
      </section>
      <section>
        <h3>Input</h3>
        <JsonBlock value={valueAt(startBody, "input")} />
      </section>
      <section>
        <h3>Output</h3>
        <JsonBlock value={valueAt(endBody, "output")} />
      </section>
      <section>
        <h3>Raw</h3>
        <JsonBlock value={spanEvents.length ? spanEvents : events.slice(0, 1)} />
      </section>
    </aside>
  );
}
