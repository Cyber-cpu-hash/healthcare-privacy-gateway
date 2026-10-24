-- Narrow read surface: no table SELECT grant or arbitrary columns/filters.
CREATE INDEX IF NOT EXISTS events_tester_feed
    ON gateway_audit.events (tester_id, occurred_at DESC, id DESC);
CREATE OR REPLACE FUNCTION gateway_audit.latest_events(tester text)
RETURNS TABLE (
    id bigint, occurred_at timestamptz, request_id uuid, endpoint text,
    event_type text, status_code integer, policy_action text,
    duration_ms bigint, request_source text
) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
    SELECT e.id, e.occurred_at, e.request_id, e.endpoint, e.event_type,
           e.status_code, e.policy_action, e.duration_ms, e.request_source
    FROM gateway_audit.events AS e
    WHERE e.tester_id = tester AND tester IS NOT NULL AND tester <> ''
    ORDER BY e.occurred_at DESC, e.id DESC
    LIMIT 100;
$$;
REVOKE ALL ON FUNCTION gateway_audit.latest_events(text) FROM PUBLIC;
-- GRANT EXECUTE ON FUNCTION gateway_audit.latest_events(text) TO "healthcare-gateway";
