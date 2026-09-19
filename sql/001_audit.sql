CREATE SCHEMA IF NOT EXISTS gateway_audit;

CREATE TABLE IF NOT EXISTS gateway_audit.events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    request_id uuid NOT NULL,
    endpoint text NOT NULL CHECK (endpoint IN ('/analyze', '/simulate')),
    event_type text NOT NULL CHECK (event_type IN ('started', 'completed', 'failed')),
    status_code integer CHECK (status_code BETWEEN 100 AND 599),
    policy_action text CHECK (policy_action IN ('ALLOW', 'MASK', 'BLOCK')),
    entity_counts jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(entity_counts) = 'object'),
    unresolved_token_count integer NOT NULL DEFAULT 0 CHECK (unresolved_token_count >= 0),
    duration_ms bigint CHECK (duration_ms >= 0),
    error_code text CHECK (error_code IN ('VALIDATION_ERROR', 'REQUEST_ERROR', 'PROCESSING_ERROR'))
);

CREATE UNIQUE INDEX IF NOT EXISTS events_request_start
    ON gateway_audit.events (request_id) WHERE event_type = 'started';
CREATE UNIQUE INDEX IF NOT EXISTS events_request_outcome
    ON gateway_audit.events (request_id) WHERE event_type <> 'started';
CREATE INDEX IF NOT EXISTS events_occurred_at ON gateway_audit.events (occurred_at);

-- Runtime access should use a separate role with INSERT only (see README).
REVOKE ALL ON gateway_audit.events FROM PUBLIC;
