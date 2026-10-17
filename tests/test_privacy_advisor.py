import json
import os
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from app import privacy_advisor as advisor
from app.main import analyze_request
from app.models import AnalysisRequest, GenerationRequest


class AdvisorTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'true'})
        environment.start()
        self.addCleanup(environment.stop)

    def test_disabled_and_oversized_do_not_call_model(self):
        with patch.object(advisor, 'run_worker') as worker:
            with patch.dict(os.environ, {'LOCAL_PRIVACY_ADVISORY_ENABLED': 'false'}):
                self.assertEqual(advisor.review('note', 'note').status, 'disabled')
            self.assertEqual(advisor.review('é' * (advisor.MAX_INPUT_BYTES // 2 + 1), 'note').status, 'input_too_long')
            worker.assert_not_called()

    def test_busy_does_not_queue(self):
        advisor._slot.acquire()
        try:
            with patch.object(advisor, 'run_worker') as worker:
                self.assertEqual(advisor.review('note', 'note').status, 'busy')
                worker.assert_not_called()
        finally:
            advisor._slot.release()

    def test_timeout_is_sanitized_and_releases_slot(self):
        with patch.object(advisor, 'run_worker', side_effect=TimeoutError('PRIVATE_NOTE')):
            result = advisor.review('synthetic', 'synthetic')
        self.assertEqual(result.status, 'unavailable')
        self.assertNotIn('PRIVATE_NOTE', result.model_dump_json())
        self.assertTrue(advisor._slot.acquire(blocking=False))
        advisor._slot.release()

    def invoke_response(self, content, **changes):
        raw = {'done': True, 'done_reason': 'stop', 'prompt_eval_count': 100,
               'message': {'role': 'assistant', 'content': json.dumps(content)}}
        raw.update(changes)
        connection = MagicMock()
        connection.getresponse.return_value.status = 200
        connection.getresponse.return_value.read.return_value = json.dumps(raw).encode()
        with patch.object(advisor.http.client, 'HTTPConnection', return_value=connection) as factory:
            result = advisor.invoke('synthetic')
        factory.assert_called_once_with('127.0.0.1', 11434, timeout=120)
        self.assertEqual(connection.request.call_args.args[:2], ('POST', '/api/chat'))
        self.assertEqual(connection.getresponse.return_value.read.call_args.args, (16385,))
        self.assertEqual(json.loads(connection.request.call_args.kwargs['body'])['keep_alive'], -1)
        connection.close.assert_called_once()
        return result

    def test_valid_output_and_fixed_transport(self):
        value = {'subject_type': 'human', 'sensitive_domains': ['mental_health'], 'original_reviewed': True, 'masked_reviewed': True, 'residual_identifiers': False, 'uncertain': False}
        self.assertEqual(self.invoke_response(value), value)

    def test_model_instructions_extra_fields_and_truncation_rejected(self):
        for value in [
            {'subject_type': '<script>', 'sensitive_domains': []},
            {'subject_type': 'human', 'sensitive_domains': [], 'reason': 'PRIVATE_NOTE'},
            {'subject_type': 'human', 'sensitive_domains': ['mental_health'] * 2},
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.invoke_response(value)
        with self.assertRaises(ValueError):
            self.invoke_response({'subject_type': 'human', 'sensitive_domains': []}, done_reason='length')

    def test_oversized_response_rejected(self):
        connection = MagicMock()
        connection.getresponse.return_value.status = 200
        connection.getresponse.return_value.read.return_value = b'x' * 16385
        with patch.object(advisor.http.client, 'HTTPConnection', return_value=connection):
            with self.assertRaises(ValueError):
                advisor.invoke('synthetic')
        connection.close.assert_called_once()

    def test_advisory_cannot_change_block_or_allow_and_audit_has_no_note(self):
        for policy, suggestion in [('BLOCK', []), ('ALLOW', ['mental_health'])]:
            review = advisor.PrivacyAdvisory(status='complete', labels=advisor.Labels(
                subject_type='animal', sensitive_domains=suggestion, original_reviewed=True, masked_reviewed=True, residual_identifiers=False, uncertain=False))
            request = SimpleNamespace(state=SimpleNamespace())
            with patch('app.main.detect_phi', return_value=[]), \
                 patch('app.main.review_privacy', return_value=review):
                note = 'PRIVATE_SYNTHETIC_NOTE depression' if policy == 'BLOCK' else 'PRIVATE_SYNTHETIC_NOTE'
                response = analyze_request(AnalysisRequest(text=note), request)
            self.assertEqual(response.policy_action, policy)
            self.assertEqual(request.state.audit_action, policy)
            self.assertNotIn('PRIVATE_SYNTHETIC_NOTE', json.dumps(request.state.privacy_advisory))
            self.assertEqual(response.privacy_advisory.mode, 'advisory')

    def test_only_approved_models_accepted(self):
        for model in ['https://attacker.example/model', 'other:cloud', '../model', '', 'llama3.2:3b', 'medgemma1.5:4b', 'gemma3:1b']:
            with self.subTest(model=model), self.assertRaises(ValueError):
                AnalysisRequest(text='note', local_model=model)
            with patch.object(advisor, 'run_worker') as worker:
                with self.assertRaises(ValueError):
                    advisor.review('note', 'note', model)
                worker.assert_not_called()

    def test_selected_model_preserved_in_success_and_skipped_results(self):
        for model in advisor.ALLOWED_MODELS:
            with patch.object(advisor, 'run_worker', return_value={'model_digest': 'sha256:' + 'a' * 64, 'labels': {
                    'subject_type': 'human', 'sensitive_domains': [], 'original_reviewed': True, 'masked_reviewed': True, 'residual_identifiers': False, 'uncertain': False}}) as worker:
                result = advisor.review('note', 'note', model)
                self.assertEqual(result.status, 'complete')
                self.assertEqual(result.model_digest, 'sha256:' + 'a' * 64)
                self.assertEqual(result.model_id, model)
                self.assertEqual(worker.call_args.kwargs, {'deadline_seconds': 120})
                self.assertEqual(worker.call_args.args[0], {'text': {'original': 'note', 'masked': 'note'}, 'model': model})
                self.assertEqual(advisor.review('x' * (advisor.MAX_INPUT_BYTES + 1), 'note', model).model_id, model)
    def test_backend_selection_and_client_override_rejection(self):
        for model in advisor.ALLOWED_MODELS:
            with patch.dict(os.environ, {'LOCAL_PRIVACY_MODEL': model}):
                self.assertEqual(advisor.configured_model(), model)
            with self.assertRaises(ValueError):
                AnalysisRequest(text='note', local_model=model)
        with patch.dict(os.environ, {'LOCAL_PRIVACY_MODEL': 'unapproved:cloud'}):
            with self.assertRaises(ValueError):
                advisor.configured_model()
        request = SimpleNamespace(state=SimpleNamespace())
        result = advisor.PrivacyAdvisory(status='disabled')
        with patch('app.main.detect_phi', return_value=[]), patch('app.main.review_privacy', return_value=result) as reviewer:
            analyze_request(AnalysisRequest(text='note'), request)
        reviewer.assert_called_once_with('note', 'note', request)

    def test_default_and_version_metadata(self):
        self.assertNotIn('local_model', AnalysisRequest.model_fields)
        result = advisor.PrivacyAdvisory(status='disabled')
        self.assertEqual(result.prompt_version, advisor.fingerprint(advisor.PROMPT))
        self.assertEqual(result.schema_version, advisor.fingerprint(advisor.Labels.model_json_schema()))
        self.assertNotEqual(result.prompt_version, advisor.fingerprint(advisor.PROMPT + 'changed'))
        self.assertIsNone(result.model_digest)

    def test_digest_lookup_is_bounded_and_exact(self):
        connection = MagicMock()
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({'models': [{'name': advisor.MODEL, 'digest': 'a' * 64}]}).encode()
        with patch.object(advisor.http.client, 'HTTPConnection', return_value=connection):
            self.assertEqual(advisor.model_digest(advisor.MODEL), 'sha256:' + 'a' * 64)
            for models in [[], [{'name': advisor.MODEL, 'digest': 'invalid'}],
                           [{'name': 'other', 'digest': 'a' * 64}]]:
                response.read.return_value = json.dumps({'models': models}).encode()
                with self.assertRaises(ValueError):
                    advisor.model_digest(advisor.MODEL)
        connection.request.assert_called_with('GET', '/api/tags')
        response.read.assert_called_with(advisor.MAX_RESPONSE_BYTES + 1)

    def test_worker_rejects_changed_model_and_preserves_digest(self):
        connection = MagicMock()
        payload = {'model': advisor.MODEL, 'text': 'synthetic'}
        digest = 'sha256:' + 'a' * 64
        with patch.object(advisor, 'invoke', return_value={'synthetic': True}), patch.object(advisor, 'model_digest', return_value=digest):
            advisor._worker(connection, payload)
        self.assertEqual(connection.send.call_args.args[0]['model_digest'], digest)
        with patch.object(advisor, 'invoke', return_value={}), patch.object(advisor, 'model_digest', side_effect=[digest, 'sha256:' + 'b' * 64]):
            advisor._worker(connection, payload)
        connection.send.assert_called_with({'error': 'unavailable'})

    def test_context_limit_tracks_inference_configuration_and_reserves_output(self):
        value = dict(subject_type='human', sensitive_domains=[], original_reviewed=True,
                     masked_reviewed=True, residual_identifiers=False, uncertain=False)
        self.assertEqual(self.invoke_response(value, prompt_eval_count=16000), value)
        for count in [0, -1, True, 16256, 16384, '100']:
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.invoke_response(value, prompt_eval_count=count)
        with patch.dict(advisor.INFERENCE_OPTIONS, {'num_ctx': 4096}):
            with self.assertRaises(ValueError):
                self.invoke_response(value, prompt_eval_count=3968)

    def test_combined_input_byte_boundary_and_full_length_note(self):
        labels = dict(subject_type='human', sensitive_domains=[], original_reviewed=True,
                      masked_reviewed=True, residual_identifiers=False, uncertain=False)
        metadata = {'labels': labels, 'model_digest': 'sha256:' + 'a' * 64}
        overhead = len(json.dumps({'original': '', 'masked': ''}, ensure_ascii=False).encode('utf-8'))
        boundary = 'a' * (advisor.MAX_INPUT_BYTES - overhead)
        with patch.object(advisor, 'run_worker', return_value=metadata) as worker:
            self.assertEqual(advisor.review(boundary, '').status, 'complete')
            worker.assert_called_once()
            worker.reset_mock()
            self.assertEqual(advisor.review(boundary + 'a', '').status, 'input_too_long')
            worker.assert_not_called()
            self.assertEqual(advisor.review('a' * 20000, 'a' * 20000).status, 'complete')
            worker.assert_called_once()
            worker.reset_mock()
            self.assertEqual(advisor.review('界' * 20000, '界' * 20000).status, 'input_too_long')
            worker.assert_not_called()
