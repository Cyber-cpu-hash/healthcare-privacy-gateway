-- Server-configured key label only; never a submitted key or patient identifier.
ALTER TABLE gateway_audit.events ADD COLUMN IF NOT EXISTS tester_id text;
CREATE INDEX IF NOT EXISTS events_tester_time
    ON gateway_audit.events (tester_id, occurred_at DESC);
