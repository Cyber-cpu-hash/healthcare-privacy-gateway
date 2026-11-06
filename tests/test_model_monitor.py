import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import model_monitor as monitor


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'status.json'
        for patcher in [patch.object(monitor, 'STATUS_PATH', self.path),
                        patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'})]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_missing_failed_stale_wrong_model_and_malformed_fail_closed(self):
        self.assertEqual(monitor.readiness(), 'unavailable')
        monitor.publish('ready')
        valid = json.loads(self.path.read_text())
        self.assertEqual(monitor.readiness(), 'ready')
        for changes in [{'status': 'unavailable'}, {'model': 'wrong'},
                        {'checked_at': 0}, {'checked_at': float('nan')},
                        {'checked_at': valid['checked_at'] + 99999}]:
            self.path.write_text(json.dumps({**valid, **changes}))
            self.assertEqual(monitor.readiness(), 'unavailable')
        for value in ['[]', 'null', '{', 'x' * 1025]:
            self.path.write_text(value)
            self.assertEqual(monitor.readiness(), 'unavailable')

    def test_monitor_detects_failure_and_recovery(self):
        with patch.object(monitor.warmup, 'ready', return_value=True), patch.object(monitor.warmup, 'main', return_value=0) as inference:
            self.assertEqual(monitor.main(), 0)
            self.assertEqual(monitor.readiness(), 'ready')
            inference.return_value = 1
            self.assertEqual(monitor.main(), 1)
            self.assertEqual(monitor.readiness(), 'unavailable')
            inference.return_value = 0
            self.assertEqual(monitor.main(), 0)
            self.assertEqual(monitor.readiness(), 'ready')
        with patch.object(monitor.warmup, 'ready', return_value=False), patch.object(monitor.warmup, 'main') as inference:
            self.assertEqual(monitor.main(), 1)
            inference.assert_not_called()

    def test_disabled_does_not_contact_ollama(self):
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'false'}), patch.object(monitor.warmup, 'ready') as ready:
            self.assertEqual(monitor.main(), 0)
            self.assertEqual(monitor.readiness(), 'disabled')
            ready.assert_not_called()

    def test_endpoint_is_cached_minimal_and_not_inference(self):
        from app.main import app
        from fastapi.testclient import TestClient
        with TestClient(app) as client, patch.object(monitor.warmup, 'main') as inference:
            self.assertEqual(client.get('/ready').status_code, 503)
            monitor.publish('ready')
            response = client.get('/ready')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'local_model': 'ready', 'pdf': 'disabled'})
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertEqual(client.get('/health').json(), {'status': 'running'})
            inference.assert_not_called()
