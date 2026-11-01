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
                            ('audit_read_limiter', RequestLimiter(requests_per_minute=30, max_concurrent=2)),
                            ('audit_global_limiter', RequestLimiter(requests_per_minute=120, max_concurrent=2))]:
            old = getattr(app.state, name)
            setattr(app.state, name, value)
            self.addCleanup(setattr, app.state, name, old)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def get(self, tester='alpha', path='/audit/events'):
        return self.client.get(path, headers={'X-API-Key': self.keys[tester]})

    def test_public_access_and_fixed_projection_across_testers(self):
        rows=[{'request_id':'synthetic-id','endpoint':'/analyze','tester_id':'private',
               'model_metadata':{'secret':'hidden', 'policy': {'sensitivity': ['HIV'],
                   'security_labels': {'meta': {'security': [{'code':'HIV'}]}}}},'text':'hidden'}] * 105
        with patch.object(PostgresAuditStore, 'public_latest_events', return_value=rows) as read:
            for headers in [{}, {'X-API-Key':'wrong'}, {'X-API-Key':self.keys['beta']}]:
                response=self.client.get('/audit/events',headers=headers)
                self.assertEqual(response.status_code,200)
                self.assertEqual(len(response.json()['events']),100)
                self.assertNotIn('hidden',response.text)
                self.assertNotIn('tester_id',response.text)
                self.assertNotIn('HIV',response.text)
                self.assertNotIn('security_labels',response.text)
                self.assertEqual(response.headers['cache-control'],'no-store')
                read.assert_called_with()

    def test_filters_rejected_and_view_does_not_write_audit(self):
        with patch.object(PostgresAuditStore,'public_latest_events',return_value=[]) as read, patch.object(PostgresAuditStore,'write') as write:
            self.assertEqual(self.client.get('/audit/events?tester_id=beta').status_code,400)
            read.assert_not_called();write.assert_not_called()

    def test_separate_ip_limit_ignores_keys_and_forwarded_headers(self):
        now=[0]
        app.state.audit_read_limiter=RequestLimiter(requests_per_minute=2,clock=lambda:now[0])
        with patch.object(PostgresAuditStore,'public_latest_events',return_value=[]) as read:
            self.assertEqual(self.get().status_code,200)
            self.assertEqual(self.get('beta').status_code,200)
            result=self.client.get('/audit/events',headers={'X-Forwarded-For':'192.0.2.77'})
            self.assertEqual(result.status_code,429)
            self.assertEqual(result.headers['retry-after'],'60')
            with TestClient(app,client=('192.0.2.12',50000)) as other:
                self.assertEqual(other.get('/audit/events').status_code,200)
            now[0]=60
            self.assertEqual(self.get().status_code,200)
            self.assertEqual(app.state.request_limiter._requests,{})

    def test_global_limit_and_capacity_counters_release(self):
        app.state.audit_global_limiter=RequestLimiter(requests_per_minute=1)
        with patch.object(PostgresAuditStore,'public_latest_events',return_value=[]):
            self.assertEqual(self.get().status_code,200)
            with TestClient(app,client=('192.0.2.44',50000)) as other:
                self.assertEqual(other.get('/audit/events').status_code,429)
            self.assertEqual(app.state.audit_read_limiter._active,0)
            self.assertEqual(app.state.audit_global_limiter._active,0)

    def test_client_tracking_is_bounded(self):
        limiter=RequestLimiter(max_clients=1)
        self.assertIsNone(limiter.admit('first'));limiter.release()
        self.assertEqual(limiter.admit('second'),(503,60))
        self.assertEqual(len(limiter._requests),1)

    def test_processing_still_requires_key(self):
        for path in ['/analyze','/generate','/chat/open']:
            self.assertEqual(self.client.post(path,json={}).status_code,401)

    def test_database_failures_and_disabled_do_not_look_like_empty_history(self):
        with patch.object(PostgresAuditStore, 'public_latest_events', side_effect=AuditUnavailable('secret')):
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
