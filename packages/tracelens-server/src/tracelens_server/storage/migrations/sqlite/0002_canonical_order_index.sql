-- S1 hardening: fully support authoritative trace order
-- (lamport, actor_id, seq) without changing query semantics.
CREATE INDEX IF NOT EXISTS ix_events_trace_canonical
ON events(project_id, trace_id, lamport, actor_id, seq);
