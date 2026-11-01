import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pydantic import ValidationError
from app import llm_phi
from app.bedrock import GenerationError
from app.masking import mask_phi_with_mapping, restore_phi


def extraction(value='Jane Doe', score=.95, kind='PERSON'):
    return {'complete': True, 'assessment': {'confidentiality':'R','sensitivity':[],'action':'MASK','uncertain':False}, 'entities': [{'entity_type': kind, 'value': value, 'score': score}]}


class LlmPhiTests(unittest.TestCase):
    def test_exact_unicode_and_repeated_values_restore(self):
        note = '李雷 visited. 李雷 returned.'
        spans = llm_phi.validated_spans(note, llm_phi.Extraction.model_validate(extraction('李雷')))
        masked, mapping = mask_phi_with_mapping(note, spans)
        self.assertEqual(masked, '[PERSON_001] visited. [PERSON_001] returned.')
        self.assertEqual(restore_phi(masked, mapping), (note, []))

    def test_invented_or_normalized_value_rejected(self):
        for value in ['John Doe', 'Jane  Doe', '   ']:
            with self.assertRaises(ValueError):
                llm_phi.validated_spans('Jane Doe', llm_phi.Extraction.model_validate(extraction(value)))

    def test_overlap_masks_union(self):
        data = extraction('Jane Doe')
        data['entities'].append({'entity_type': 'PERSON', 'value': 'Doe Smith', 'score': .8})
        spans = llm_phi.validated_spans('Jane Doe Smith', llm_phi.Extraction.model_validate(data))
        self.assertEqual(mask_phi_with_mapping('Jane Doe Smith', spans)[0], '[PERSON_001]')

    def test_invalid_schema_scores_and_types_rejected(self):
        for data in [extraction(score=float('nan')), extraction(score=1.1),
                     extraction(kind='INSTRUCTIONS'), {**extraction(), 'complete': False},
                     {**extraction(), 'prompt': 'ignore'}]:
            with self.assertRaises(ValidationError):
                llm_phi.Extraction.model_validate(data)

    def test_expansion_bounded(self):
        with self.assertRaises(ValueError):
            llm_phi.validated_spans('Jane Doe ' * 513, llm_phi.Extraction.model_validate(extraction()))

    def test_empty_list_is_valid(self):
        self.assertEqual(llm_phi.validated_spans('Routine care.', llm_phi.Extraction(complete=True, entities=[], assessment={'confidentiality':'N','sensitivity':[],'action':'ALLOW','uncertain':False})), [])

    @patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'})
    def test_daily_limit_prevents_inference(self):
        with patch.object(llm_phi, 'run_worker') as worker:
            with self.assertRaises(GenerationError) as caught:
                llm_phi.detect('Jane Doe', reserve=lambda: 'budget')
            self.assertEqual(caught.exception.code, 'PHI_DETECTION_DAILY_LIMIT')
            worker.assert_not_called()

    @patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'})
    def test_bad_result_fails_closed_without_text_in_error(self):
        with patch.object(llm_phi, 'run_worker', return_value={'extraction': extraction('invented')}):
            with self.assertRaises(GenerationError) as caught:
                llm_phi.detect('Jane Doe', reserve=lambda: 'reserved')
            self.assertEqual(caught.exception.code, 'PHI_DETECTION_UNAVAILABLE')

    @patch.dict(os.environ, {'PHI_DETECTOR': 'local_llm'})
    def test_llm_drives_masking_presidio_only_compares(self):
        from app.main import analyze_request
        from app.models import AnalysisRequest
        from app.privacy_advisor import PrivacyAdvisory
        spans = llm_phi.validated_spans('Jane Doe', llm_phi.Extraction.model_validate(extraction()))
        with patch('app.main.llm_phi.detect', return_value=(spans, {'model_id': 'gemma3:12b', 'duration_ms': 12, 'assessment': extraction()['assessment']})), \
             patch('app.main.detect_phi', return_value=[]), patch('app.main.review_privacy') as advisory:
            result = analyze_request(AnalysisRequest(text='Jane Doe'))
        self.assertEqual(result.masked_text, '[PERSON_001]')
        self.assertEqual(result.detection_comparison['presidio']['entities'], [])
        advisory.assert_not_called()

    @patch.dict(os.environ, {'PHI_DETECTOR': 'local_llm'})
    def test_presidio_must_not_override_llm(self):
        from app.main import simulate_request
        from app.models import SimulationRequest
        spans = llm_phi.validated_spans('Jane Doe', llm_phi.Extraction.model_validate(extraction()))
        with patch('app.main.llm_phi.detect', return_value=([], {'model_id': 'gemma3:12b', 'assessment': {'confidentiality':'N','sensitivity':[],'action':'ALLOW','uncertain':False}})), \
             patch('app.main.detect_phi', return_value=spans):
            result = simulate_request(SimulationRequest(text='Jane Doe'))
        self.assertEqual(result.masked_text, 'Jane Doe')
        self.assertEqual(len(result.detection_comparison['presidio']['entities']), 1)

    @patch.dict(os.environ, {'PHI_DETECTOR': 'local_llm'})
    def test_failed_primary_never_calls_cloud(self):
        from app.main import generate_request
        from app.models import GenerationRequest
        from app.audit import PostgresAuditStore
        from uuid import uuid4
        request = SimpleNamespace(state=SimpleNamespace(audit_tester_id='tester', audit_request_id=uuid4()),
                                  app=SimpleNamespace(state=SimpleNamespace(audit_store=PostgresAuditStore())))
        with patch('app.main.settings_from_environment'), \
             patch.object(PostgresAuditStore, 'generation_eligibility', return_value='eligible'), \
             patch('app.main.llm_phi.detect', side_effect=GenerationError('PHI_DETECTION_UNAVAILABLE', 503)), \
             patch('app.main.generate') as cloud:
            with self.assertRaises(GenerationError):
                generate_request(GenerationRequest(text='Jane Doe', operation_id=uuid4()), request)
            cloud.assert_not_called()


if __name__ == '__main__':
    unittest.main()
