-- Public demo feed: fixed safe columns across all testers; no arbitrary filters.
CREATE INDEX IF NOT EXISTS events_public_feed
    ON gateway_audit.events (occurred_at DESC, id DESC);
CREATE OR REPLACE FUNCTION gateway_audit.public_latest_events()
RETURNS TABLE (
    occurred_at timestamptz, request_id uuid, endpoint text,
    event_type text, status_code integer, policy_action text,
    duration_ms bigint, request_source text
) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
    SELECT e.occurred_at, e.request_id, e.endpoint, e.event_type,
           e.status_code, e.policy_action, e.duration_ms, e.request_source
    FROM gateway_audit.events AS e
    ORDER BY e.occurred_at DESC, e.id DESC
    LIMIT 100;
$$;
REVOKE ALL ON FUNCTION gateway_audit.public_latest_events() FROM PUBLIC;
-- GRANT EXECUTE ON FUNCTION gateway_audit.public_latest_events() TO "healthcare-gateway";
