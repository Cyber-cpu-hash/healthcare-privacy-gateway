-- Apply as schema owner before enabling Bedrock. No clinical content is stored.
ALTER TABLE gateway_audit.events DROP CONSTRAINT IF EXISTS events_endpoint_check;
ALTER TABLE gateway_audit.events ADD CONSTRAINT events_endpoint_check
    CHECK (endpoint IN ('/analyze', '/simulate', '/generate'));
ALTER TABLE gateway_audit.events ADD COLUMN IF NOT EXISTS model_metadata jsonb NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS gateway_audit.generation_attempts (
    tester_id text NOT NULL,
    operation_id uuid NOT NULL,
    request_id uuid NOT NULL,
    reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tester_id, operation_id)
);
CREATE INDEX IF NOT EXISTS generation_tester_time
    ON gateway_audit.generation_attempts(tester_id, reserved_at);
REVOKE ALL ON gateway_audit.generation_attempts FROM PUBLIC;

-- Runtime can reserve an attempt but cannot read/delete the ledger or undo quotas.
-- The per-tester transaction lock serializes reservations across processes/restarts.
CREATE OR REPLACE FUNCTION gateway_audit.reserve_generation(
    tester text, operation uuid, request uuid, daily_limit integer
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE used bigint;
BEGIN
    IF tester IS NULL OR tester = '' OR operation IS NULL OR request IS NULL
       OR daily_limit IS NULL OR daily_limit < 1 OR daily_limit > 1000 THEN
        RAISE EXCEPTION 'Invalid reservation';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(tester, 19374));
    IF EXISTS (SELECT 1 FROM gateway_audit.generation_attempts
               WHERE tester_id = tester AND operation_id = operation) THEN
        RETURN 'duplicate';
    END IF;
    SELECT count(*) INTO used FROM gateway_audit.generation_attempts
        WHERE tester_id = tester
          AND reserved_at >= date_trunc('day', clock_timestamp(), 'UTC');
    IF used >= daily_limit THEN
        RETURN 'budget';
    END IF;
    INSERT INTO gateway_audit.generation_attempts(tester_id, operation_id, request_id)
        VALUES (tester, operation, request);
    RETURN 'reserved';
END;
$$;
REVOKE ALL ON FUNCTION gateway_audit.reserve_generation(text, uuid, uuid, integer) FROM PUBLIC;
-- Deployment-specific role grant (execute as owner, substitute your runtime role):
-- GRANT EXECUTE ON FUNCTION gateway_audit.reserve_generation(text, uuid, uuid, integer) TO "healthcare-gateway";
