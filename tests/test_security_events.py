import json
import os
import unittest
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.audit import AuditUnavailable, DisabledAuditStore
from app.main import app
from app.request_limits import RequestLimiter


class SecurityEventTests(unittest.TestCase):
    def setUp(self):
        self.key = "security-test-" + "x" * 40
        env = patch.dict(os.environ, {"GATEWAY_API_KEYS": json.dumps({"tester-1": self.key})})
        env.start()
        self.addCleanup(env.stop)
        for name, value in [("request_limiter", RequestLimiter()), ("audit_store", DisabledAuditStore())]:
            self.addCleanup(setattr, app.state, name, getattr(app.state, name))
            setattr(app.state, name, value)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def logged_request(self, expected, path="/analyze", key=None, body=None, headers=None):
        request_headers = {"Content-Type": "application/json", "X-API-Key": key or self.key, "X-Request-ID": "SECRET_HEADER",
                           "X-Forwarded-For": "203.0.113.77"}
        request_headers.update(headers or {})
        with self.assertLogs("gateway.security", level="INFO") as captured:
            response = self.client.post(path, content=body or b'{"text":"SECRET_CLINICAL_TEXT"}', headers=request_headers)
        self.assertEqual(len(captured.records), 1)
        event = json.loads(captured.records[0].getMessage())
        self.assertEqual(event["event"], expected)
        self.assertEqual(event["request_id"], response.headers["X-Request-ID"])
        UUID(event["request_id"])
        serialized = json.dumps(event)
        for secret in [self.key, "SECRET_CLINICAL_TEXT", "SECRET_HEADER", "SECRET_QUERY", "SECRET_PATH", "203.0.113.77"]:
            self.assertNotIn(secret, serialized)
        return response, event

    def test_auth_failure_has_no_secrets_or_untrusted_identity(self):
        response, event = self.logged_request("authentication_failed", path="/analyze?patient=SECRET_QUERY", key="invalid-SECRET_HEADER")
        self.assertEqual(response.status_code, 401)
        self.assertIsNone(event["tester"])

    def test_unknown_path_is_never_logged(self):
        _, event = self.logged_request("not_found", path="/SECRET_PATH?note=SECRET_QUERY")
        self.assertEqual(event["endpoint"], "other")

    def test_size_rate_and_capacity_events_include_authenticated_tester(self):
        _, event = self.logged_request("body_too_large", body=b"x" * 102401)
        self.assertEqual(event["tester"], "tester-1")
        app.state.request_limiter = RequestLimiter(requests_per_minute=1)
        with patch("app.main.detect_phi", return_value=[]):
            self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': self.key})
        self.logged_request("rate_limited")
        app.state.request_limiter = RequestLimiter()
        app.state.request_limiter._active = 2
        self.logged_request("capacity_exceeded")

    def test_validation_and_processing_errors_do_not_log_input_or_exception(self):
        self.logged_request("validation_failed", body=b'{"text":null}')
        with patch("app.main.detect_phi", side_effect=ValueError("SECRET_CLINICAL_TEXT")):
            response, _ = self.logged_request("processing_error")
        self.assertEqual(response.status_code, 500)

    def test_audit_failure_is_logged_while_postgresql_is_optional(self):
        with patch.object(app.state.audit_store, "write", side_effect=AuditUnavailable("SECRET_CLINICAL_TEXT")):
            self.logged_request("audit_unavailable")

    def test_policy_block_logged_without_sensitivity_details(self):
        from app.policy_engine import decide
        decision = decide('depression', [], 'simulate', 'local')
        with patch("app.main.detect_phi", return_value=[]), patch("app.main.decide", return_value=decision):
            response, event = self.logged_request("policy_blocked", path="/simulate")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("sensitivity", event)

    def test_success_is_not_a_security_event(self):
        with patch("app.main.detect_phi", return_value=[]), self.assertNoLogs("gateway.security"):
            response = self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': self.key})
        self.assertEqual(response.status_code, 200)
