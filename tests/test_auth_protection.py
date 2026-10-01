import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.audit import DisabledAuditStore
from app.main import app
from app.request_limits import RequestLimiter


class AuthProtectionTests(unittest.TestCase):
    def setUp(self):
        self.key = 'k' * 43
        env = patch.dict(os.environ, {'GATEWAY_API_KEYS': json.dumps({'tester-1': self.key})})
        env.start()
        self.addCleanup(env.stop)
        for name, value in [('request_limiter', RequestLimiter()), ('audit_store', DisabledAuditStore())]:
            self.addCleanup(setattr, app.state, name, getattr(app.state, name))
            setattr(app.state, name, value)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_duplicates_and_oversized_keys_never_reach_processing(self):
        for endpoint in ['/analyze', '/simulate']:
            for headers in [[('X-API-Key', self.key), ('X-API-Key', self.key)],
                            [('X-API-Key', 'bad'), ('X-API-Key', self.key)],
                            [('X-API-Key', 'x' * 129)]]:
                with patch('app.main.detect_phi') as detector:
                    response = self.client.post(endpoint, json={'text': 'routine'}, headers=headers)
                self.assertEqual(response.status_code, 401)
                detector.assert_not_called()
                self.assertNotIn(self.key, response.text)

    def test_failure_throttle_cannot_be_bypassed_by_forwarded_headers(self):
        for n in range(20):
            response = self.client.post('/analyze' if n % 2 else '/simulate', json={'text': 'routine'},
                                        headers={'X-API-Key': 'wrong', 'X-Forwarded-For': f'192.0.2.{n}'})
            self.assertEqual(response.status_code, 401)
        with self.assertLogs('gateway.security') as logs:
            response = self.client.post('/simulate', json={'text': 'routine'})
        self.assertEqual(response.status_code, 429)
        self.assertTrue(1 <= int(response.headers['Retry-After']) <= 60)
        self.assertIn('authentication_rate_limited', ''.join(logs.output))
        with patch('app.main.detect_phi', return_value=[]):
            self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': self.key}).status_code, 200)

    def test_expiration_isolation_and_bounded_storage(self):
        now = [0]
        limiter = RequestLimiter(clock=lambda: now[0], auth_failures_per_minute=1, max_auth_clients=2)
        self.assertIsNone(limiter.record_auth_failure('a'))
        self.assertEqual(limiter.record_auth_failure('a'), 60)
        self.assertIsNone(limiter.record_auth_failure('b'))
        self.assertEqual(limiter.record_auth_failure('c'), 60)
        self.assertEqual(len(limiter._auth_failures), 2)
        now[0] = 60
        self.assertIsNone(limiter.record_auth_failure('a'))
        self.assertIsNone(limiter.record_auth_failure('c'))

    def test_maximum_valid_key_length_and_invalid_configuration(self):
        with patch.dict(os.environ, {'GATEWAY_API_KEYS': json.dumps({'tester': 'x' * 128})}), patch('app.main.detect_phi', return_value=[]):
            self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}, headers={'X-API-Key': 'x' * 128}).status_code, 200)
        with patch.dict(os.environ, {'GATEWAY_API_KEYS': json.dumps({'tester': 'x' * 129})}):
            for _ in range(22):
                self.assertEqual(self.client.post('/analyze', json={'text': 'routine'}).status_code, 503)
        self.assertEqual(len(app.state.request_limiter._auth_failures), 0)
