import json
import os
import sys
import unittest
from dataclasses import asdict
from types import ModuleType
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.audit import AuditEvent, AuditUnavailable, DisabledAuditStore, PostgresAuditStore, create_audit_store
from app.main import app
from app.request_limits import RequestLimiter


class MemoryAuditStore:
    def __init__(self, fail_on=None):
        self.events = []
        self.calls = 0
        self.fail_on = fail_on

    def write(self, event):
        self.calls += 1
        if self.calls == self.fail_on:
            raise AuditUnavailable("Audit database unavailable")
        self.events.append(event)


def synthetic_detection(text):
    if "Alice" not in text:
        return []
    start = text.index("Alice")
    return [{"entity_type": "PERSON", "value": "Alice", "start": start,
             "end": start + 5, "score": 0.9}]


class AuditRouteTests(unittest.TestCase):
    def setUp(self):
        original_limiter = app.state.request_limiter
        app.state.request_limiter = RequestLimiter()
        self.addCleanup(setattr, app.state, "request_limiter", original_limiter)
        self.auth_environment = patch.dict(os.environ, {"GATEWAY_API_KEY": "test-key-" + "a" * 32, "AUDIT_EXECUTION_SOURCE": "unit_test"})
        self.auth_environment.start()
        self.addCleanup(self.auth_environment.stop)
        self.original_store = app.state.audit_store
        self.store = MemoryAuditStore()
        app.state.audit_store = self.store
        self.client = TestClient(app, headers={"X-API-Key": "test-key-" + "a" * 32})
        self.detector = patch("app.main.detect_phi", side_effect=synthetic_detection)
        self.detector.start()

    def tearDown(self):
        self.detector.stop()
        self.client.close()
        app.state.audit_store = self.original_store

    def test_restoration_limit_is_safe_audited_and_clears_mapping(self):
        mapping = {"[PERSON_001]": "PRIVATE_VALUE" * 1000}
        with patch("app.main.mask_phi_with_mapping", return_value=("[PERSON_001]", mapping)):
            with self.assertLogs("gateway.security", level="INFO") as captured:
                response = self.client.post("/simulate", json={
                    "text": "Alice", "simulated_response": "[PERSON_001]" * 10,
                })
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "RESTORATION_LIMIT_EXCEEDED")
        self.assertNotIn("PRIVATE_VALUE", response.text)
        self.assertEqual(mapping, {})
        self.assertEqual(self.store.events[-1].event_type, "failed")
        self.assertEqual(self.store.events[-1].error_code, "REQUEST_ERROR")
        self.assertEqual(self.store.events[-1].status_code, 422)
        self.assertIn("restoration_limit_exceeded", "".join(captured.output))
        self.assertNotIn("PRIVATE_VALUE", "".join(captured.output))
        self.assertEqual(self.client.post("/simulate", json={"text": "Alice"}).status_code, 200)

    def test_success_has_correlated_events_without_sensitive_content(self):
        response = self.client.post("/simulate", json={
            "text": "Alice called.", "research_project": "PRIVATE_PROJECT",
            "simulated_response": "Call [PERSON_001] [PRIVATE_MARKER]",
        }, headers={"X-Request-ID": "PRIVATE_HEADER"})
        self.assertEqual(response.status_code, 200)
        start, finish = self.store.events
        self.assertEqual(start.request_source, 'unit_test')
        self.assertEqual(finish.request_source, 'unit_test')
        self.assertEqual(start.tester_id, "legacy")
        self.assertEqual(finish.tester_id, "legacy")
        self.assertEqual(start.event_type, "started")
        self.assertEqual(finish.event_type, "completed")
        self.assertEqual(start.request_id, finish.request_id)
        self.assertEqual(UUID(response.headers["X-Request-ID"]), finish.request_id)
        self.assertEqual(finish.entity_counts, {"PERSON": 1})
        self.assertEqual(finish.unresolved_token_count, 1)
        self.assertEqual(finish.policy_action, "MASK")
        self.assertGreaterEqual(finish.duration_ms, 0)
        serialized = json.dumps([asdict(e) for e in self.store.events], default=str)
        for secret in ("Alice", "PRIVATE_PROJECT", "PRIVATE_MARKER", "PRIVATE_HEADER", "[PERSON_001]"):
            self.assertNotIn(secret, serialized)

    def test_analyze_allow_and_block_are_audited(self):
        for text, action in [("Routine follow-up", "ALLOW"), ("Alice has depression", "BLOCK")]:
            with self.subTest(action=action):
                response = self.client.post("/analyze", json={"text": text})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.store.events[-1].policy_action, action)

    def test_source_classification_and_untrusted_test_headers(self):
        cases = [({}, 'api'), ({'X-Gateway-Client': 'ui'}, 'ui'),
                 ({'X-Gateway-Client': 'unit_test'}, 'api'),
                 ({'X-Gateway-Client': 'PRIVATE_VALUE'}, 'api'),
                 ([('X-Gateway-Client','ui'), ('X-Gateway-Client','ui')], 'api')]
        with patch.dict(os.environ, {'AUDIT_EXECUTION_SOURCE': 'live'}):
            for headers, expected in cases:
                before = len(self.store.events)
                response = self.client.post('/analyze', json={'text':'Routine note'}, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual([e.request_source for e in self.store.events[before:]], [expected, expected])
            self.client.post('/analyze', json={}, headers={'X-Gateway-Client': 'ui'})
            self.assertEqual(self.store.events[-1].request_source, 'ui')
        for source in ['unit_test', 'automated_test']:
            with patch.dict(os.environ, {'AUDIT_EXECUTION_SOURCE': source}):
                self.client.post('/analyze', json={'text':'Routine note'}, headers={'X-Gateway-Client': 'ui'})
                self.assertEqual(self.store.events[-1].request_source, source)

    def test_blocked_simulation_is_audited(self):
        response = self.client.post("/simulate", json={"text": "Alice has depression"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["restored_text"])
        self.assertEqual(self.store.events[-1].policy_action, "BLOCK")

    def test_validation_failure_does_not_echo_or_log_input(self):
        response = self.client.post("/analyze", json={"text": {"secret": "PRIVATE_VALUE"}})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("PRIVATE_VALUE", response.text)
        self.assertEqual(self.store.events[-1].error_code, "VALIDATION_ERROR")
        self.assertEqual(self.store.events[-1].event_type, "failed")

    def test_processing_failure_has_safe_error(self):
        with patch("app.main.detect_phi", side_effect=RuntimeError("PRIVATE_VALUE")):
            response = self.client.post("/analyze", json={"text": "Alice"})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("PRIVATE_VALUE", response.text)
        self.assertEqual(self.store.events[-1].error_code, "PROCESSING_ERROR")

    def test_initial_audit_failure_stops_processing(self):
        app.state.audit_store = MemoryAuditStore(fail_on=1)
        with patch("app.main.detect_phi") as detector:
            response = self.client.post("/analyze", json={"text": "Alice"})
        self.assertEqual(response.status_code, 503)
        detector.assert_not_called()
        self.assertIn("X-Request-ID", response.headers)

    def test_final_audit_failure_does_not_release_processed_response(self):
        app.state.audit_store = MemoryAuditStore(fail_on=2)
        response = self.client.post("/simulate", json={"text": "Alice"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Alice", response.text)
        self.assertEqual(len(app.state.audit_store.events), 1)

    def test_health_check_does_not_require_audit_database(self):
        app.state.audit_store = MemoryAuditStore(fail_on=1)
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(app.state.audit_store.calls, 0)

    def test_disabled_mode_processes_both_routes_without_database_writes(self):
        with patch.dict(os.environ, {"AUDIT_LOGGING_ENABLED": "false", "DATABASE_URL": "unused"}):
            app.state.audit_store = create_audit_store()
        with patch.object(PostgresAuditStore, "write") as write:
            for endpoint in ("/analyze", "/simulate"):
                response = self.client.post(endpoint, json={"text": "Alice"})
                self.assertEqual(response.status_code, 200)
                self.assertIn("X-Request-ID", response.headers)
            self.assertEqual(self.client.get("/health").json(), {"status": "running"})
            write.assert_not_called()

    def test_disabled_mode_preserves_block_policy_and_validation(self):
        app.state.audit_store = DisabledAuditStore()
        response = self.client.post("/simulate", json={"text": "Alice has depression"})
        self.assertEqual(response.json()["policy_action"], "BLOCK")
        self.assertIsNone(response.json()["restored_text"])
        self.assertEqual(self.client.post("/simulate", json={}).status_code, 422)


class AuditStoreTests(unittest.TestCase):
    def test_audit_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsInstance(create_audit_store(), DisabledAuditStore)
        with patch.dict(os.environ, {"AUDIT_LOGGING_ENABLED": "true"}):
            self.assertIsInstance(create_audit_store(), PostgresAuditStore)
        with patch.dict(os.environ, {"AUDIT_LOGGING_ENABLED": "typo"}):
            with self.assertRaises(ValueError):
                create_audit_store()

    def test_connect_does_not_print_credentials(self):
        driver = ModuleType("psycopg")
        driver.connect = MagicMock()
        with patch.dict(sys.modules, {"psycopg": driver}):
            with patch.dict(os.environ, {"DATABASE_URL": "postgresql://user:SECRET@localhost/test"}):
                with patch("builtins.print") as output:
                    PostgresAuditStore()._connect()
        output.assert_not_called()
        driver.connect.assert_called_once()

    def test_insert_is_parameterized_and_connection_scope_commits(self):
        # A tiny driver adapter stand-in allows unit tests before installation.
        json_module = ModuleType("psycopg.types.json")
        json_module.Jsonb = lambda value: value
        event = AuditEvent(uuid4(), "/analyze", "completed", 200, "MASK", {"PERSON": 2})
        connection = MagicMock()
        connection.__enter__.return_value = connection
        with patch.dict(sys.modules, {"psycopg.types.json": json_module}):
            with patch.object(PostgresAuditStore, "_connect", return_value=connection):
                PostgresAuditStore().write(event)
        query, values = connection.execute.call_args.args
        self.assertIn("VALUES (%s", query)
        self.assertNotIn(str(event.request_id), query)
        self.assertEqual(values[0], event.request_id)
        self.assertEqual(values[5], {"PERSON": 2})
        connection.__exit__.assert_called_once_with(None, None, None)

    def test_database_error_is_sanitized(self):
        json_module = ModuleType("psycopg.types.json")
        json_module.Jsonb = lambda value: value
        with patch.dict(sys.modules, {"psycopg.types.json": json_module}):
            with patch.object(PostgresAuditStore, "_connect", side_effect=RuntimeError("PASSWORD")):
                with self.assertRaisesRegex(AuditUnavailable, "^Audit database unavailable$"):
                    PostgresAuditStore().write(AuditEvent(uuid4(), "/analyze", "started"))

    def test_missing_configuration_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(AuditUnavailable):
                PostgresAuditStore()._connect()


@unittest.skipUnless(os.environ.get("AUDIT_TEST_DATABASE_URL"), "Requires a dedicated PostgreSQL test database")
class PostgresIntegrationTests(unittest.TestCase):
    def test_schema_and_committed_event(self):
        import psycopg

        database_url = os.environ["AUDIT_TEST_DATABASE_URL"]
        event = AuditEvent(uuid4(), "/simulate", "completed", 200, "MASK", {"PERSON": 1}, request_source="unit_test")
        with patch.dict(os.environ, {"DATABASE_URL": database_url}):
            store = PostgresAuditStore()
            store.initialize()
            store.initialize()
            store.write(event)
            try:
                with psycopg.connect(database_url) as connection:
                    row = connection.execute(
                        "SELECT entity_counts, policy_action, occurred_at, request_source FROM gateway_audit.events WHERE request_id = %s",
                        (event.request_id,),
                    ).fetchone()
                self.assertEqual(row[:2], ({"PERSON": 1}, "MASK"))
                self.assertIsNotNone(row[2].tzinfo)
                self.assertEqual(row[3], 'unit_test')
            finally:
                with psycopg.connect(database_url) as connection:
                    connection.execute("DELETE FROM gateway_audit.events WHERE request_id = %s", (event.request_id,))

    def test_public_feed_spans_testers_with_fixed_projection_and_order(self):
        import psycopg
        from psycopg.rows import dict_row
        database_url = os.environ["AUDIT_TEST_DATABASE_URL"]
        with patch.dict(os.environ, {"DATABASE_URL": database_url}):
            PostgresAuditStore().initialize()
        with psycopg.connect(database_url, row_factory=dict_row) as connection:
            try:
                expected = []
                for index in range(105):
                    request_id = uuid4()
                    expected.insert(0, request_id)
                    connection.execute(
                        "INSERT INTO gateway_audit.events (request_id,endpoint,event_type,tester_id,occurred_at) "
                        "VALUES (%s,'/analyze','started',%s,now() + interval '1 day' + %s * interval '1 second')",
                        (request_id, 'alpha' if index % 2 else 'beta', index),
                    )
                rows = connection.execute("SELECT * FROM gateway_audit.public_latest_events()").fetchall()
                self.assertEqual([row['request_id'] for row in rows], expected[:100])
                self.assertEqual(set(rows[0]), {'occurred_at','request_id','endpoint','event_type',
                                               'status_code','policy_action','duration_ms','request_source'})
            finally:
                connection.rollback()
