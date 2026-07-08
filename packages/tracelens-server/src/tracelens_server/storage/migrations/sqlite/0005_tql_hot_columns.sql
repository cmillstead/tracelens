-- S3.3a TQL search projections.
--
-- The event body column stores serialized protobuf bytes, not JSON. These
-- additive hot columns expose the SPEC_5 §20 searchable event fields without
-- teaching SQL to inspect hostile payload/body content.

ALTER TABLE events ADD COLUMN finish_reason TEXT;
ALTER TABLE events ADD COLUMN router_chosen TEXT;
ALTER TABLE events ADD COLUMN validation_passed INTEGER;
ALTER TABLE events ADD COLUMN validation_validator TEXT;
ALTER TABLE events ADD COLUMN retrieval_post_filter_count INTEGER;
ALTER TABLE events ADD COLUMN retrieval_threshold REAL;

CREATE INDEX IF NOT EXISTS ix_events_tql_model_finish
ON events(project_id, trace_id, body_type, finish_reason);

CREATE INDEX IF NOT EXISTS ix_events_tql_router_chosen
ON events(project_id, trace_id, body_type, router_chosen);

CREATE INDEX IF NOT EXISTS ix_events_tql_validation
ON events(project_id, trace_id, body_type, validation_validator, validation_passed);

CREATE INDEX IF NOT EXISTS ix_events_tql_retrieval
ON events(project_id, trace_id, body_type, retrieval_post_filter_count);
