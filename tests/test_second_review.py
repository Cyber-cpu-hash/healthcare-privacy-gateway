import unittest
from unittest.mock import patch
from app import privacy_advisor as gate
import os

class PairedReviewTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'})
        env.start()
        self.addCleanup(env.stop)
    def test_full_pair_size_and_failures_withhold(self):
        with patch.object(gate, 'run_worker') as worker:
            result = gate.review('x'*gate.MAX_INPUT_BYTES, 'x')
            self.assertEqual(result.status, 'input_too_long')
            self.assertEqual(result.mode, 'advisory')
            worker.assert_not_called()
        with patch.object(gate, 'run_worker', side_effect=TimeoutError):
            self.assertEqual(gate.review('note', 'note').status, 'unavailable')
        self.assertTrue(gate._slot.acquire(blocking=False))
        try:
            self.assertEqual(gate.review('note', 'note').status, 'busy')
        finally:
            gate._slot.release()

    def test_strict_output_and_pair_sent_locally(self):
        clean = dict(subject_type='human', original_reviewed=True, masked_reviewed=True, sensitive_domains=[], residual_identifiers=False, uncertain=False)
        with patch.object(gate, 'run_worker', return_value={'model_digest': 'sha256:' + 'a' * 64, 'labels': clean}) as worker:
            result = gate.review('SYNTHETIC_NAME', '[PERSON_001]')
            self.assertEqual(result.mode, 'advisory')
            self.assertIn('SYNTHETIC_NAME', worker.call_args.args[0]['text']['original'])
            self.assertNotIn('SYNTHETIC_NAME', result.model_dump_json())
        for change in [{'original_reviewed':False}, {'masked_reviewed':False}, {'uncertain':'false'},
                       {'sensitive_domains':['unknown']}, {'reason':'PRIVATE'}, {'sensitive_domains':['hiv','hiv']}]:
            with patch.object(gate, 'run_worker', return_value={'model_digest': 'sha256:' + 'a' * 64, 'labels':{**clean, **change}}):
                self.assertEqual(gate.review('note', 'note').status, 'unavailable')
