import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app, detect_for_request
from app.detector_config import configured_detector, DetectorConfigurationError
from app.policy_engine import decide, PolicyUnavailable
from app.bedrock import GenerationError
from app import warm_local_model


@contextmanager
def detector_setting(value):
    with patch.dict(os.environ):
        os.environ.pop('PHI_DETECTOR', None)
        if value is not None:
            os.environ['PHI_DETECTOR'] = value
        yield


class DetectorConfigurationTests(unittest.TestCase):
    def test_missing_empty_invalid_and_whitespace_abort_startup(self):
        for value in (None, '', ' ', 'LOCAL_LLM', 'local_llm ', 'unexpected-private-value'):
            with self.subTest(value=value), detector_setting(value):
                with self.assertRaises(DetectorConfigurationError) as caught:
                    with TestClient(app):
                        self.fail('Startup accepted invalid detector configuration')
                self.assertNotIn('unexpected-private-value', str(caught.exception))

    def test_both_explicit_modes_start_successfully(self):
        for value in ('local_llm', 'presidio'):
            with self.subTest(value=value), detector_setting(value), TestClient(app) as client:
                self.assertEqual(configured_detector(), value)
                self.assertEqual(client.get('/health').status_code, 200)

    def test_runtime_missing_configuration_never_calls_either_detector(self):
        for value in (None, '', 'invalid'):
            with detector_setting(value), patch('app.main.detect_phi') as presidio, \
                 patch('app.main.llm_phi.detect') as llm:
                with self.assertRaises(GenerationError) as caught:
                    detect_for_request('Synthetic note.', None)
                self.assertEqual(caught.exception.code, 'PHI_DETECTION_UNAVAILABLE')
                presidio.assert_not_called()
                llm.assert_not_called()
                with self.assertRaises(PolicyUnavailable):
                    decide('Synthetic note.', [], 'generate', 'openai')

    def test_legacy_detector_requires_explicit_selection(self):
        with detector_setting('presidio'), patch('app.main.detect_phi', return_value=[]) as presidio, \
             patch('app.main.llm_phi.detect') as llm:
            self.assertEqual(detect_for_request('Synthetic note.', None), ([], None))
            presidio.assert_called_once()
            llm.assert_not_called()

    def test_warmup_and_check_fail_without_inference_for_invalid_config(self):
        for value in (None, '', 'invalid'):
            for check_only in (False, True):
                with detector_setting(value), patch.object(warm_local_model, 'ready') as ready, \
                     patch.object(warm_local_model.advisor, 'review') as review, patch('builtins.print'):
                    self.assertEqual(warm_local_model.main(check_only=check_only), 1)
                    ready.assert_not_called()
                    review.assert_not_called()


if __name__ == '__main__':
    unittest.main()
