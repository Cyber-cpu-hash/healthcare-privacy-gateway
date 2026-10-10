-- Historical rows cannot reliably be classified from endpoint or tester alone.
ALTER TABLE gateway_audit.events ADD COLUMN IF NOT EXISTS request_source text
    NOT NULL DEFAULT 'unknown'
    CHECK (request_source IN ('unknown', 'ui', 'api', 'unit_test', 'automated_test'));
CREATE INDEX IF NOT EXISTS events_source_time
    ON gateway_audit.events (request_source, occurred_at DESC);
