import unittest

from fastapi.testclient import TestClient
from app.main import app


class FrontendTests(unittest.TestCase):
    def test_landing_and_minimal_health_are_separate(self):
        with TestClient(app) as client:
            landing = client.get('/')
            self.assertIn('text/html', landing.headers['content-type'])
            self.assertIn('Useful insights.', landing.text)
            self.assertIn('href="/app/"', landing.text)
            self.assertEqual(client.get('/health').json(), {'status': 'running'})
            self.assertNotIn('/', client.get('/openapi.json').json()['paths'])

    def test_public_ui_and_assets_have_security_headers(self):
        with TestClient(app) as client:
            for path in ['/', '/app/landing.css', '/app/', '/app/app.js', '/app/styles.css', '/app/favicon.svg']:
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['cache-control'], 'no-store')
                self.assertIn("frame-ancestors 'none'", response.headers['content-security-policy'])
                self.assertIn("connect-src 'self'", response.headers['content-security-policy'])
            self.assertEqual(client.get('/health').json()['status'], 'running')
            self.assertEqual(client.get('/app/').headers['content-type'].split(';')[0], 'text/html')

    def test_static_mount_does_not_expose_application_files(self):
        with TestClient(app) as client:
            for path in ['/app/main.py', '/app/.env', '/app/%2e%2e/auth.py']:
                self.assertEqual(client.get(path).status_code, 404)
