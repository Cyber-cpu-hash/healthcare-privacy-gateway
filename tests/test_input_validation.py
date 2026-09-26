import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.audit import DisabledAuditStore
from app.main import app
from app.models import ClinicalRequest, SimulationRequest
from app.request_limits import RequestLimiter


class InputValidationTests(unittest.TestCase):
    def test_rejects_invalid_text_and_projects(self):
        for value in ['', ' \t\r\n', None, 123, True, [], {}, 'x' * 20001, 'note\0', 'note\x1b', '\ud800']:
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValidationError):
                ClinicalRequest(text=value)
        for value in ['', 'x' * 65, '../study', '<script>', 'two words', 'study\n', 42, 'étude']:
            with self.subTest(project_type=type(value).__name__), self.assertRaises(ValidationError):
                ClinicalRequest(text='note', research_project=value)

    def test_preserves_clinical_unicode_punctuation_and_code_as_data(self):
        note = "  José 李: glucose < 70; O'Brien\r\nDose 5 µg\t<script>alert(1)</script>; SELECT * FROM notes; import os  "
        result = ClinicalRequest(text=note, research_project='study-2026_01')
        self.assertEqual(result.text, note)
        self.assertEqual(len(ClinicalRequest(text='é' * 20000).text), 20000)
        self.assertEqual(ClinicalRequest(text='note', research_project='x' * 64).research_project, 'x' * 64)

    def test_simulated_response_limits_and_unknown_fields(self):
        for value in ['x' * 20001, 'bad\x7f', 123, {}, '\udfff']:
            with self.assertRaises(ValidationError):
                SimulationRequest(text='note', simulated_response=value)
        for value in [None, '', 'a' * 20000, 'Unicode 李\n\t<>']:
            self.assertEqual(SimulationRequest(text='note', simulated_response=value).simulated_response, value)
        with self.assertRaises(ValidationError):
            ClinicalRequest(text='note', bypass_security=True)

    def test_api_rejects_before_detection_and_logs_no_input(self):
        key = 'validation-test-' + 'x' * 40
        previous_limiter, previous_store = app.state.request_limiter, app.state.audit_store
        app.state.request_limiter = RequestLimiter(requests_per_minute=100)
        app.state.audit_store = DisabledAuditStore()
        self.addCleanup(setattr, app.state, 'request_limiter', previous_limiter)
        self.addCleanup(setattr, app.state, 'audit_store', previous_store)
        with patch.dict(os.environ, {'GATEWAY_API_KEYS': json.dumps({'tester': key})}), TestClient(app) as client:
            for route in ['/analyze', '/simulate']:
                for body in [{'text': 'PRIVATE_INPUT', 'research_project': '../PRIVATE_PROJECT'}, {'text': 'PRIVATE_INPUT', 'unexpected': True}, {'text': '\0PRIVATE_INPUT'}]:
                    with patch('app.main.detect_phi') as detector, self.assertLogs('gateway.security') as logs:
                        response = client.post(route, json=body, headers={'X-API-Key': key})
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(response.json(), {'detail': 'Invalid request body'})
                    detector.assert_not_called()
                    for secret in ['PRIVATE_INPUT', 'PRIVATE_PROJECT', key]:
                        self.assertNotIn(secret, response.text + ''.join(logs.output))
                for content_type in [None, 'text/plain', 'application/x-www-form-urlencoded']:
                    headers = {'X-API-Key': key}
                    if content_type:
                        headers['Content-Type'] = content_type
                    with patch('app.main.detect_phi') as detector:
                        response = client.post(route, content=b'{"text":"note"}', headers=headers)
                    self.assertEqual(response.status_code, 415)
                    detector.assert_not_called()
            with patch('app.main.detect_phi', return_value=[]):
                self.assertEqual(client.post('/analyze', content=b'{"text":"note"}', headers={'X-API-Key': key, 'Content-Type': 'application/json; charset=utf-8'}).status_code, 200)
