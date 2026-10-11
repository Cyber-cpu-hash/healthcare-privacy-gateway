import contextlib
import io
import os
import unittest
from unittest.mock import patch
from evaluation import compare_bedrock


class EvaluationProviderTests(unittest.TestCase):
    def test_wrong_provider_exits_before_client_or_calls(self):
        for provider in ['openai', 'unknown', '']:
            with self.subTest(provider=provider), patch.dict(os.environ, {
                'GENERATION_PROVIDER': provider, 'BEDROCK_ENABLED': 'true',
                'AUDIT_LOGGING_ENABLED': 'true'}, clear=True), \
                 patch('sys.argv', ['compare_bedrock', '--live']), \
                 patch('fastapi.testclient.TestClient') as client, \
                 contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                compare_bedrock.main()
            client.assert_not_called()
