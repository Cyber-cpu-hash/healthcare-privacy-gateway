"""PostgreSQL audit storage. Never pass clinical text or mappings to this module."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID


class AuditUnavailable(Exception):
    """Safe error without database credentials or driver error details."""


@dataclass(frozen=False)
class AuditEvent:
    request_id: UUID
    endpoint: str
    event_type: str
    status_code: int | None = None
    policy_action: str | None = None
    entity_counts: dict[str, int] = field(default_factory=dict)
    unresolved_token_count: int = 0
    duration_ms: int | None = None
    error_code: str | None = None
    tester_id: str | None = None
    model_metadata: dict = field(default_factory=dict)
    request_source: str = "unknown"


class DisabledAuditStore:
    """Explicit temporary mode: no audit events are stored."""

    def write(self, event: AuditEvent):
        pass


def create_audit_store():
    execution_source()
    enabled = os.environ.get("AUDIT_LOGGING_ENABLED", "false").strip().lower()
    if enabled == "false":
        return DisabledAuditStore()
    if enabled == "true":
        return PostgresAuditStore()
    raise ValueError("AUDIT_LOGGING_ENABLED must be true or false")


def execution_source():
    """Trusted process configuration; never inferred from submitted headers."""
    source = os.environ.get("AUDIT_EXECUTION_SOURCE", "live")
    if source not in {"live", "unit_test", "automated_test"}:
        raise ValueError("Invalid AUDIT_EXECUTION_SOURCE")
    return source


class PostgresAuditStore:
    def public_latest_events(self):
        try:
            from psycopg.rows import dict_row
            with self._connect() as connection:
                with connection.cursor(row_factory=dict_row) as cursor:
                    cursor.execute('SELECT * FROM gateway_audit.public_latest_events()')
                    return cursor.fetchall()
        except Exception:
            raise AuditUnavailable('Audit database unavailable') from None

    def latest_events(self, tester_id):
        try:
            from psycopg.rows import dict_row
            with self._connect() as connection:
                with connection.cursor(row_factory=dict_row) as cursor:
                    cursor.execute('SELECT * FROM gateway_audit.latest_events(%s)', (tester_id,))
                    return cursor.fetchall()
        except Exception:
            raise AuditUnavailable('Audit database unavailable') from None

    def _connect(self):
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            raise AuditUnavailable("Audit database unavailable")
        # Lazy import keeps diagnostics/tests usable before the driver is installed.
        import psycopg

        return psycopg.connect(
            database_url, connect_timeout=5,
            options="-c statement_timeout=5000 -c lock_timeout=3000",
        )

    def write(self, event: AuditEvent):
        try:
            from psycopg.types.json import Jsonb

            with self._connect() as connection:
                connection.execute(
                    """INSERT INTO gateway_audit.events
                    (request_id, endpoint, event_type, status_code, policy_action,
                     entity_counts, unresolved_token_count, duration_ms, error_code, tester_id, model_metadata, request_source)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (event.request_id, event.endpoint, event.event_type,
                     event.status_code, event.policy_action, Jsonb(event.entity_counts),
                     event.unresolved_token_count, event.duration_ms, event.error_code, event.tester_id,
                     Jsonb(event.model_metadata), event.request_source),
                )
        except Exception:
            raise AuditUnavailable("Audit database unavailable") from None

    def generation_eligibility(self, tester_id, operation_id, daily_limit):
        """Read-only early rejection; reserve_generation remains authoritative."""
        try:
            with self._connect() as connection:
                return connection.execute(
                    "SELECT gateway_audit.generation_eligibility(%s, %s, %s)",
                    (tester_id, operation_id, daily_limit),
                ).fetchone()[0]
        except Exception:
            raise AuditUnavailable("Audit database unavailable") from None

    def reserve_generation(self, tester_id, operation_id, request_id, daily_limit):
        try:
            with self._connect() as connection:
                return connection.execute(
                    "SELECT gateway_audit.reserve_generation(%s, %s, %s, %s)",
                    (tester_id, operation_id, request_id, daily_limit),
                ).fetchone()[0]
        except Exception:
            raise AuditUnavailable("Audit database unavailable") from None

    def reserve_local_review(self, tester_id, request_id, daily_limit):
        try:
            with self._connect() as connection:
                return connection.execute(
                    "SELECT gateway_audit.reserve_local_review(%s, %s, %s)",
                    (tester_id, request_id, daily_limit),
                ).fetchone()[0]
        except Exception:
            raise AuditUnavailable("Local review budget unavailable") from None

    def initialize(self):
        """Explicit setup using an owner connection; never run on request paths."""
        try:
            with self._connect() as connection:
                for migration in sorted((Path(__file__).parent.parent / "sql").glob("*.sql")):
                    connection.execute(migration.read_text())
        except Exception:
            raise AuditUnavailable("Audit database initialization failed") from None


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Initialize the PostgreSQL audit schema")
    parser.add_argument("--init-schema", action="store_true", required=True)
    parser.parse_args()
    try:
        PostgresAuditStore().initialize()
    except AuditUnavailable:
        raise SystemExit("Audit setup failed. Check DATABASE_URL, driver installation, and database access.")
    print("Audit schema initialized.")
