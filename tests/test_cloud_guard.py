import os
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.audit import PostgresAuditStore, AuditUnavailable
from app.bedrock import GenerationError
from app.cloud_guard import check, uncovered_entities
from app.main import generate_request
from app.models import GenerationRequest
from app.openai_provider import OpenAISettings
from app.policy_engine import decide


def entity(start, end, kind='PERSON'):
    return {'start': start, 'end': end, 'entity_type': kind, 'value': 'Jane Doe', 'score': .9}


class CloudGuardTests(unittest.TestCase):
    def test_partial_mask_is_not_full_coverage(self):
        full = entity(0, 8)
        self.assertEqual(uncovered_entities([entity(0, 4)], [full]), [full])
        self.assertEqual(uncovered_entities([entity(0, 4), entity(4, 8)], [full]), [])
        self.assertEqual(uncovered_entities([entity(0, 3), entity(4, 8)], [full]), [full])

    def test_empty_llm_cannot_override_independent_findings(self):
        result = check([], [entity(0, 8)], 'Jane Doe', {}, lambda text: [])
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(result['uncovered_original_count'], 1)

    def test_only_generated_tokens_excluded_from_rescan(self):
        detector = MagicMock(return_value=[])
        check([], [], '[PERSON_001] [PERSON_Jane_Doe]', {'[PERSON_001]': 'Jane Doe'}, detector)
        self.assertEqual(detector.call_args.args[0], '[PERSON_001] [PERSON_Jane_Doe]')

    def test_generated_token_findings_excluded_but_literal_and_crossing_spans_block(self):
        masked = '[PERSON_001] [PERSON_Jane_Doe]'
        mapping = {'[PERSON_001]': 'Jane Doe'}
        self.assertEqual(check([], [], masked, mapping, lambda text: [entity(1, 11)])['status'], 'passed')
        self.assertEqual(check([], [], masked, mapping, lambda text: [entity(14, 28)])['status'], 'blocked')
        self.assertEqual(check([], [], masked, mapping, lambda text: [entity(1, 20)])['status'], 'blocked')

    def test_rescan_can_veto_even_when_original_scan_missed(self):
        result = check([], [], 'Jane Doe', {}, lambda text: [entity(0, 8)])
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(result['residual_count'], 1)

    def test_ssn_blocks_regardless_of_model_label_or_absence(self):
        for note in ['Synthetic SSN: 123-45-6789.', 'SSN: 123456789',
                     'Social security number: 123456789', 'SSN: １２３－４５－６７８９',
                     'SSN: 123–45–6789', 'SSN: 123 45 6789']:
            for entities in [[], [entity(0, 1, 'MEDICAL_RECORD_NUMBER')], [entity(0, 1, 'OTHER_IDENTIFIER')]]:
                result = decide(note, entities, 'generate', 'openai')
                self.assertEqual(result.action, 'BLOCK', note)
                self.assertIn('SYSTEM_BLOCK_SSN', result.matched_rule_ids)

    def test_regular_numbers_do_not_trigger_contextual_ssn_rule(self):
        for note in ['MRN: 123456789', 'DOB: 1968-03-14', 'Phone: 408-555-1234']:
            self.assertNotIn('SYSTEM_BLOCK_SSN', decide(note, [], 'analyze', 'local').matched_rule_ids)

    def setup_call(self, stack, primary, independent, residual=None):
        stack.enter_context(patch.dict(os.environ, {'PHI_DETECTOR': 'local_llm'}))
        store = MagicMock(spec=PostgresAuditStore)
        store.generation_eligibility.return_value = 'eligible'
        store.reserve_generation.return_value = 'reserved'
        request = SimpleNamespace(state=SimpleNamespace(audit_tester_id='tester', audit_request_id=uuid4()),
            app=SimpleNamespace(state=SimpleNamespace(audit_store=store)))
        stack.enter_context(patch('app.main.settings_from_environment', return_value=OpenAISettings()))
        llm = stack.enter_context(patch('app.main.llm_phi.detect', return_value=(primary, {'model_id':'gemma3:12b', 'assessment': {'confidentiality':'N','sensitivity':[],'action':'ALLOW','uncertain':False}})))
        detector = stack.enter_context(patch('app.main.detect_phi', side_effect=[independent, residual or []]))
        cloud = stack.enter_context(patch('app.main.generate', return_value={
            'text':'[PERSON_001] attended.' if primary else 'Routine.', 'metadata':{'model_id':'test','input_tokens':10,'output_tokens':5}}))
        return store, request, llm, detector, cloud

    def test_reference_findings_do_not_block_or_add_masks(self):
        with ExitStack() as stack:
            store, request, _, _, cloud = self.setup_call(stack, [], [entity(0, 8)])
            result = generate_request(GenerationRequest(text='Jane Doe', operation_id=uuid4()), request)
            self.assertEqual(result.policy_action, 'ALLOW')
            self.assertEqual(result.masked_text, 'Jane Doe')
            self.assertEqual(result.detection_comparison['cloud_guard']['status'], 'findings')
            self.assertNotIn('Jane Doe', str(request.state.phi_detection))
            store.reserve_generation.assert_called_once()
            cloud.assert_called_once()

    def test_configured_block_skips_cloud_reservation_and_dispatch(self):
        with ExitStack() as stack:
            store, request, _, _, cloud = self.setup_call(stack, [], [])
            result = generate_request(GenerationRequest(text='HIV screen negative.', operation_id=uuid4()), request)
            self.assertEqual(result.policy_action, 'BLOCK')
            self.assertEqual(result.policy.model_action, 'ALLOW')
            self.assertIn('BLOCK_HIV', request.state.audit_policy['configured_rule_ids'])
            store.reserve_generation.assert_not_called()
            cloud.assert_not_called()

    def test_reference_failure_does_not_block_cloud(self):
        with ExitStack() as stack:
            store, request, _, detector, cloud = self.setup_call(stack, [], [])
            detector.side_effect = [[], RuntimeError('synthetic sensitive text')]
            result = generate_request(GenerationRequest(text='Routine', operation_id=uuid4()), request)
            self.assertEqual(result.detection_comparison['cloud_guard']['status'], 'unavailable')
            self.assertNotIn('synthetic sensitive text', str(result))
            store.reserve_generation.assert_called_once()
            cloud.assert_called_once()

    def test_covered_identifiers_still_generate_and_restore(self):
        with ExitStack() as stack:
            store, request, _, _, cloud = self.setup_call(stack, [entity(0, 8)], [entity(0, 8)])
            result = generate_request(GenerationRequest(text='Jane Doe', operation_id=uuid4()), request)
            self.assertEqual(result.restored_text, 'Jane Doe attended.')
            self.assertEqual(result.detection_comparison['cloud_guard']['status'], 'clear')
            self.assertEqual(cloud.call_args.args[0], '[PERSON_001]')
            store.reserve_generation.assert_called_once()

    def test_missing_assessment_cannot_reach_cloud(self):
        from app.policy_engine import PolicyUnavailable
        with ExitStack() as stack:
            store, request, llm, _, cloud = self.setup_call(stack, [], [])
            llm.return_value = ([], {'model_id': 'test'})
            with self.assertRaises(PolicyUnavailable):
                generate_request(GenerationRequest(text='Routine', operation_id=uuid4()), request)
            cloud.assert_not_called()
            store.reserve_generation.assert_not_called()

    def test_initial_presidio_outage_remains_reference_only(self):
        with ExitStack() as stack:
            store, request, _, detector, cloud = self.setup_call(stack, [], [])
            detector.side_effect = RuntimeError('PRIVATE')
            result = generate_request(GenerationRequest(text='Routine', operation_id=uuid4()), request)
            self.assertEqual(result.detection_comparison['presidio']['status'], 'unavailable')
            self.assertEqual(result.detection_comparison['cloud_guard']['status'], 'unavailable')
            self.assertNotIn('PRIVATE', str(result))
            cloud.assert_called_once()

    def test_duplicate_budget_and_storage_failure_skip_all_detection(self):
        for outcome, code in [('duplicate', 'GENERATION_ALREADY_ATTEMPTED'),
                              ('budget', 'GENERATION_DAILY_LIMIT'), ('invalid', 'GENERATION_AUDIT_UNAVAILABLE'),
                              (AuditUnavailable(), 'GENERATION_AUDIT_UNAVAILABLE')]:
            with ExitStack() as stack:
                store, request, llm, detector, cloud = self.setup_call(stack, [], [])
                if isinstance(outcome, Exception): store.generation_eligibility.side_effect = outcome
                else: store.generation_eligibility.return_value = outcome
                with self.assertRaises(GenerationError) as caught:
                    generate_request(GenerationRequest(text='Routine', operation_id=uuid4()), request)
                self.assertEqual(caught.exception.code, code)
                llm.assert_not_called(); detector.assert_not_called(); cloud.assert_not_called()
                store.reserve_generation.assert_not_called()

    def test_final_reservation_still_blocks_races(self):
        with ExitStack() as stack:
            store, request, _, _, cloud = self.setup_call(stack, [], [])
            store.reserve_generation.return_value = 'duplicate'
            with self.assertRaises(GenerationError) as caught:
                generate_request(GenerationRequest(text='Routine', operation_id=uuid4()), request)
            self.assertEqual(caught.exception.code, 'GENERATION_ALREADY_ATTEMPTED')
            cloud.assert_not_called()
