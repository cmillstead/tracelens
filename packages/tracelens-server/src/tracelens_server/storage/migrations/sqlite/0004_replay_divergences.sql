-- S2.6 replay divergence persistence and replay failure metadata.
--
-- Additive only: existing S2.1/S2.2 rows default to no divergences and no
-- provider/budget metadata.

ALTER TABLE replay_sessions ADD COLUMN divergences TEXT DEFAULT '[]';
ALTER TABLE replay_sessions ADD COLUMN error_code TEXT;
ALTER TABLE replay_sessions ADD COLUMN error_message TEXT;
ALTER TABLE replay_sessions ADD COLUMN provider_calls INTEGER DEFAULT 0;
ALTER TABLE replay_sessions ADD COLUMN budget_projected_usd REAL DEFAULT 0;

CREATE INDEX IF NOT EXISTS ix_replay_sessions_result ON replay_sessions(result_trace);
