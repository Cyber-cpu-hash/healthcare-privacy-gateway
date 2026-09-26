import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.audit import DisabledAuditStore, PostgresAuditStore
from app.main import app
from app.request_limits import RequestLimiter


class APIKeyTests(unittest.TestCase):
    def setUp(self):
        original_limiter = app.state.request_limiter
        app.state.request_limiter = RequestLimiter()
        self.addCleanup(setattr, app.state, "request_limiter", original_limiter)
        self.key = "test-only-" + "k" * 40
        environment = patch.dict(os.environ, {"GATEWAY_API_KEY": self.key})
        environment.start()
        self.addCleanup(environment.stop)
        original_store = app.state.audit_store
        self.addCleanup(setattr, app.state, "audit_store", original_store)
        app.state.audit_store = DisabledAuditStore()
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_missing_and_wrong_keys_stop_processing_on_both_routes(self):
        for endpoint in ("/analyze", "/simulate"):
            for headers in ({}, {"X-API-Key": "wrong"}):
                with self.subTest(endpoint=endpoint, headers=headers):
                    with patch("app.main.detect_phi") as detector:
                        response = self.client.post(endpoint, json={"text": "synthetic"}, headers=headers)
                    self.assertEqual(response.status_code, 401)
                    self.assertNotIn(self.key, response.text)
                    detector.assert_not_called()

    def test_correct_key_allows_processing(self):
        with patch("app.main.detect_phi", return_value=[]):
            for endpoint in ("/analyze", "/simulate"):
                response = self.client.post(endpoint, json={"text": "routine"}, headers={"X-API-Key": self.key})
                self.assertEqual(response.status_code, 200)

    def test_unconfigured_or_short_key_fails_closed(self):
        for value in ("", "short"):
            with patch.dict(os.environ, {"GATEWAY_API_KEY": value}):
                self.assertEqual(self.client.post("/analyze", json={"text": "routine"}).status_code, 503)

    def test_auth_precedes_body_parsing_and_audit_database(self):
        app.state.audit_store = PostgresAuditStore()
        with patch.object(PostgresAuditStore, "write") as write:
            response = self.client.post("/analyze", content="not json", headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 401)
        write.assert_not_called()

    def test_query_string_key_is_not_accepted(self):
        response = self.client.post("/simulate", params={"api_key": self.key}, json={"text": "routine"})
        self.assertEqual(response.status_code, 401)

    def test_health_and_docs_are_public_and_schema_declares_auth(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/docs").status_code, 200)
        schema = self.client.get("/openapi.json").json()
        self.assertEqual(schema["components"]["securitySchemes"]["APIKeyHeader"]["name"], "X-API-Key")
        for endpoint in ("/analyze", "/simulate"):
            self.assertEqual(schema["paths"][endpoint]["post"]["security"], [{"APIKeyHeader": []}])
        self.assertNotIn(self.key, str(schema))
