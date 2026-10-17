-- Local-only review attempts; no clinical content or API keys. UTC reset.
CREATE TABLE IF NOT EXISTS gateway_audit.local_review_attempts (
    tester_id text NOT NULL,
    request_id uuid NOT NULL,
    reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tester_id, request_id)
);
CREATE INDEX IF NOT EXISTS local_review_tester_time
    ON gateway_audit.local_review_attempts(tester_id, reserved_at);
REVOKE ALL ON gateway_audit.local_review_attempts FROM PUBLIC;

-- Runtime can reserve an attempt but cannot read/delete the ledger or undo quotas.
-- The per-tester transaction lock serializes reservations across processes/restarts.
CREATE OR REPLACE FUNCTION gateway_audit.reserve_local_review(
    tester text, request uuid, daily_limit integer
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE used bigint;
BEGIN
    IF tester IS NULL OR tester = '' OR request IS NULL
       OR daily_limit IS NULL OR daily_limit < 1 OR daily_limit > 1000 THEN
        RAISE EXCEPTION 'Invalid reservation';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(tester, 19375));
    IF EXISTS (SELECT 1 FROM gateway_audit.local_review_attempts
               WHERE tester_id = tester AND request_id = request) THEN
        RETURN 'duplicate';
    END IF;
    SELECT count(*) INTO used FROM gateway_audit.local_review_attempts
        WHERE tester_id = tester
          AND reserved_at >= date_trunc('day', clock_timestamp(), 'UTC');
    IF used >= daily_limit THEN
        RETURN 'budget';
    END IF;
    INSERT INTO gateway_audit.local_review_attempts(tester_id, request_id)
        VALUES (tester, request);
    RETURN 'reserved';
END;
$$;
REVOKE ALL ON FUNCTION gateway_audit.reserve_local_review(text, uuid, integer) FROM PUBLIC;
-- Deployment-specific role grant (execute as owner, substitute your runtime role):
-- GRANT EXECUTE ON FUNCTION gateway_audit.reserve_local_review(text, uuid, integer) TO "healthcare-gateway";
