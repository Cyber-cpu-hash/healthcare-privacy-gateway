import json
import os
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
from app import warm_local_model as warmup


class WarmupTests(unittest.TestCase):
    def test_disabled_does_not_contact_model(self):
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'false'}), patch.object(warmup.advisor, 'review') as review:
            self.assertEqual(warmup.main(), 0)
            review.assert_not_called()

    def test_warmup_checks_completion_and_readiness(self):
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'}), patch.object(warmup.advisor, 'review', return_value=SimpleNamespace(status='complete')) as review, patch.object(warmup, 'ready', return_value=True):
            self.assertEqual(warmup.main(), 0)
            self.assertEqual(review.call_args.args[0], review.call_args.args[1])
            review.reset_mock()
            self.assertEqual(warmup.main(check_only=True), 0)
            review.assert_not_called()
        with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'}), patch.object(warmup.advisor, 'review', return_value=SimpleNamespace(status='unavailable')), patch.object(warmup, 'ready') as ready:
            self.assertEqual(warmup.main(), 1)
            ready.assert_not_called()

    def test_readiness_requires_selected_model_gpu_and_context(self):
        item = {'name': warmup.advisor.MODEL, 'size_vram': 100, 'context_length': 16384}
        for changes, expected in [({}, True), ({'name': 'wrong'}, False), ({'size_vram': 0}, False), ({'context_length': 2048}, False)]:
            with self.subTest(changes=changes):
                connection = MagicMock()
                response = connection.getresponse.return_value
                response.status = 200
                response.read.return_value = json.dumps({'models': [{**item, **changes}]}).encode()
                with patch.object(warmup.http.client, 'HTTPConnection', return_value=connection):
                    self.assertEqual(warmup.ready(), expected)
                connection.close.assert_called_once()
        with patch.object(warmup.http.client, 'HTTPConnection') as factory:
            factory.return_value.getresponse.side_effect = OSError()
            self.assertFalse(warmup.ready())
