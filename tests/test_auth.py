import json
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
        os.environ.pop("GATEWAY_API_KEYS", None)
        self.addCleanup(environment.stop)
        original_store = app.state.audit_store
        self.addCleanup(setattr, app.state, "audit_store", original_store)
        app.state.audit_store = DisabledAuditStore()
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_verify_key_checks_auth_without_processing_or_database(self):
        with patch('app.main.detect_phi') as detector, patch('app.main.review_privacy') as reviewer, patch.object(app.state.audit_store, 'write') as audit:
            response = self.client.post('/auth/verify', json={}, headers={'X-API-Key': self.key})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'status': 'verified'})
            self.assertEqual(response.headers['cache-control'], 'no-store')
            detector.assert_not_called()
            reviewer.assert_not_called()
            audit.assert_not_called()
        for headers in [{}, {'X-API-Key': 'wrong'}, [('X-API-Key', self.key), ('X-API-Key', self.key)]]:
            response = self.client.post('/auth/verify', json={}, headers=headers)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn(self.key, response.text)

    def test_verify_key_is_rate_limited(self):
        app.state.request_limiter = RequestLimiter(requests_per_minute=1)
        for expected in [200, 429]:
            response = self.client.post('/auth/verify', json={}, headers={'X-API-Key': self.key})
            self.assertEqual(response.status_code, expected)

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

    def test_three_named_keys_have_independent_quotas_and_replace_legacy_key(self):
        keys = {f"tester-{n}": f"tester-{n}-" + "x" * 40 for n in range(1, 4)}
        with patch.dict(os.environ, {"GATEWAY_API_KEYS": json.dumps(keys)}), patch("app.main.detect_phi", return_value=[]):
            self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': self.key}).status_code, 401)
            for key in keys.values():
                for n in range(10):
                    response = self.client.post('/analyze' if n % 2 else '/simulate', json={'text': 'routine'}, headers={'X-API-Key': key})
                    self.assertEqual(response.status_code, 200)
                self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': key}).status_code, 429)

    def test_bad_multi_key_configuration_fails_closed_without_legacy_fallback(self):
        for value in ('', 'invalid', '[]', '{}', 'null', '{"tester":123}', '{"tester":"short"}',
                      json.dumps({'a': self.key, 'b': self.key}), json.dumps({'': self.key})):
            with self.subTest(value=value), patch.dict(os.environ, {'GATEWAY_API_KEYS': value}):
                response = self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': self.key})
                self.assertEqual(response.status_code, 503)
                self.assertNotIn(self.key, response.text)

    def test_removing_one_tester_revokes_only_that_key(self):
        keys = {'tester-1': 'a' * 43, 'tester-2': 'b' * 43}
        with patch.dict(os.environ, {'GATEWAY_API_KEYS': json.dumps(keys)}), patch('app.main.detect_phi', return_value=[]):
            self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': keys['tester-1']}).status_code, 200)
            os.environ['GATEWAY_API_KEYS'] = json.dumps({'tester-2': keys['tester-2']})
            self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': keys['tester-1']}).status_code, 401)
            self.assertEqual(self.client.post('/simulate', json={'text': 'routine'}, headers={'X-API-Key': keys['tester-2']}).status_code, 200)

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
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/docs").status_code, 200)
        schema = self.client.get("/openapi.json").json()
        self.assertEqual(schema["components"]["securitySchemes"]["APIKeyHeader"]["name"], "X-API-Key")
        for endpoint in ("/analyze", "/simulate"):
            self.assertEqual(schema["paths"][endpoint]["post"]["security"], [{"APIKeyHeader": []}])
        self.assertNotIn(self.key, str(schema))
