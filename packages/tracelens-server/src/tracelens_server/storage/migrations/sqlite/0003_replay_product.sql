-- S2.1/S2.2 replay product support.
--
-- Full checkpoint payloads are needed for freeze closure. The original S1
-- schema stored only CheckpointRef metadata; this additive column stores the
-- serialized tlp.v2.Checkpoint when it is recoverable from ingest.

ALTER TABLE checkpoints ADD COLUMN body BLOB;

CREATE INDEX IF NOT EXISTS ix_bundles_trace ON bundles(trace_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_replay_sessions_original ON replay_sessions(original_trace, created_at DESC);
