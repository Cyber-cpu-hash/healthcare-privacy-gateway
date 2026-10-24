import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.audit import PostgresAuditStore, AuditUnavailable, DisabledAuditStore
from app.request_limits import RequestLimiter


class AuditFeedTests(unittest.TestCase):
    def setUp(self):
        self.keys = {'alpha': 'a' * 40, 'beta': 'b' * 40}
        environment = patch.dict(os.environ, {'GATEWAY_API_KEYS': json.dumps(self.keys)})
        environment.start()
        self.addCleanup(environment.stop)
        for name, value in [('audit_store', PostgresAuditStore()),
                            ('request_limiter', RequestLimiter()),
                            ('audit_read_limiter', RequestLimiter(requests_per_minute=2, max_concurrent=1))]:
            old = getattr(app.state, name)
            setattr(app.state, name, value)
            self.addCleanup(setattr, app.state, name, old)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def get(self, tester='alpha', path='/audit/events'):
        return self.client.get(path, headers={'X-API-Key': self.keys[tester]})

    def test_authentication_before_database_and_no_key_in_errors(self):
        with patch.object(PostgresAuditStore, 'latest_events') as read:
            for headers in [{}, {'X-API-Key': 'wrong'},
                            [('X-API-Key', self.keys['alpha']), ('X-API-Key', self.keys['beta'])]]:
                response = self.client.get('/audit/events', headers=headers)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers['cache-control'], 'no-store')
                self.assertNotIn(self.keys['alpha'], response.text)
            read.assert_not_called()

    def test_tester_scope_no_filters_and_no_audit_write(self):
        with patch.object(PostgresAuditStore, 'latest_events', return_value=[]) as read, patch.object(PostgresAuditStore, 'write') as write:
            for tester in self.keys:
                response = self.get(tester)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['events'], [])
                read.assert_called_with(tester)
            self.assertEqual(self.get(path='/audit/events?tester_id=beta').status_code, 400)
            self.assertEqual(read.call_count, 2)
            write.assert_not_called()

    def test_separate_rate_limit_and_retry_after_with_recovery(self):
        now = [0]
        app.state.audit_read_limiter = RequestLimiter(requests_per_minute=2, clock=lambda: now[0])
        with patch.object(PostgresAuditStore, 'latest_events', return_value=[]) as read:
            self.assertEqual(self.get().status_code, 200)
            self.assertEqual(self.get().status_code, 200)
            response = self.get()
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers['retry-after'], '60')
            self.assertEqual(self.get('beta').status_code, 200)
            self.assertEqual(read.call_count, 3)
            now[0] = 60
            self.assertEqual(self.get().status_code, 200)
            self.assertEqual(app.state.request_limiter._requests, {})

    def test_database_failures_and_disabled_do_not_look_like_empty_history(self):
        with patch.object(PostgresAuditStore, 'latest_events', side_effect=AuditUnavailable('secret')):
            response = self.get()
            self.assertEqual(response.status_code, 503)
            self.assertNotIn('secret', response.text)
            self.assertEqual(app.state.audit_read_limiter._active, 0)
        app.state.audit_store = DisabledAuditStore()
        self.assertEqual(self.get().status_code, 503)

    def test_public_page_has_csp_and_no_embedded_credentials(self):
        response = self.client.get('/app/audit.html')
        self.assertEqual(response.status_code, 200)
        self.assertIn("script-src 'self'", response.headers['content-security-policy'])
        self.assertEqual(response.headers['cache-control'], 'no-store')
        for key in self.keys.values():
            self.assertNotIn(key, response.text)
