-- Read-only optimization. The atomic reservation remains mandatory before egress.
CREATE OR REPLACE FUNCTION gateway_audit.generation_eligibility(
    tester text, operation uuid, daily_limit integer
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE used bigint;
BEGIN
    IF tester IS NULL OR tester = '' OR operation IS NULL
       OR daily_limit IS NULL OR daily_limit < 1 OR daily_limit > 1000 THEN
        RAISE EXCEPTION 'Invalid eligibility check';
    END IF;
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
    RETURN 'eligible';
END;
$$;
REVOKE ALL ON FUNCTION gateway_audit.generation_eligibility(text, uuid, integer) FROM PUBLIC;
-- Grant only EXECUTE to the deployment's runtime role, never ledger table access.
-- GRANT EXECUTE ON FUNCTION gateway_audit.generation_eligibility(text, uuid, integer) TO "healthcare-gateway";
