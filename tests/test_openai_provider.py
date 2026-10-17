import copy
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from app import openai_provider as provider
from app.bedrock import GenerationError
import test_generation as route_tests


def response():
    return {"status": "completed", "usage": {"input_tokens": 40, "output_tokens": 10},
            "output": [{"type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": "[PERSON_001] attended."}]}]}


class OpenAIAdapterTests(unittest.TestCase):
    def test_settings_disabled_missing_key_and_model_allowlist(self):
        for env, code in [({}, "GENERATION_DISABLED"),
                          ({"OPENAI_ENABLED": "true"}, "GENERATION_CONFIGURATION_ERROR"),
                          ({"OPENAI_ENABLED": "true", "OPENAI_API_KEY": "x"*40,
                            "OPENAI_MODEL": "arbitrary"}, "GENERATION_CONFIGURATION_ERROR")]:
            with patch.dict(os.environ, env, clear=True), self.assertRaises(GenerationError) as error:
                provider.OpenAISettings.from_environment()
            self.assertEqual(error.exception.code, code)

    def test_payload_contains_only_masked_note_and_fixed_controls(self):
        payload = provider.responses_payload("[PERSON_001] attended.", provider.MODEL)
        self.assertFalse(payload['store'])
        self.assertFalse(payload['background'])
        self.assertFalse(payload['stream'])
        self.assertEqual(payload['tools'], [])
        self.assertEqual(payload['max_output_tokens'], 512)
        self.assertEqual(payload['input'], [{'role': 'user', 'content': '[PERSON_001] attended.'}])
        with self.assertRaises(GenerationError):
            provider.responses_payload('x'*45001, provider.MODEL)

    def test_response_validation(self):
        valid = response()
        self.assertEqual(provider.parse_response(valid, 'req_test')['metadata']['input_tokens'], 40)
        invalid = []
        for status in ['incomplete', 'failed']:
            value = copy.deepcopy(valid)
            value['status'] = status
            invalid.append(value)
        for block in [{'type': 'refusal', 'refusal': 'secret'},
                      {'type': 'output_text', 'text': 'x'*20001}]:
            value = copy.deepcopy(valid)
            value['output'][0]['content'] = [block]
            invalid.append(value)
        value = copy.deepcopy(valid)
        value['output'] = [{'type': 'function_call'}]
        invalid.append(value)
        for value in invalid:
            self.assertIn('error', provider.parse_response(value, 'req_test'))
        for request_id in ['bad\nsecret', None]:
            with self.assertRaises(GenerationError):
                provider.parse_response(valid, request_id)

    def test_transport_fixed_destination_no_retry_and_bounded_read(self):
        for status, body, expected in [(200, json.dumps(response()).encode(), 'text'),
                                       (302, b'secret', 'error'), (401, b'secret', 'error'),
                                       (200, b'x'*(provider.MAX_WIRE_BYTES+1), 'error')]:
            client, conn = MagicMock(), MagicMock()
            upstream = client.getresponse.return_value
            upstream.status = status
            upstream.read.return_value = body
            upstream.getheader.return_value = 'req_test'
            with patch.dict(os.environ, {'OPENAI_API_KEY': 'x'*40}), patch(
                    'app.openai_provider.http.client.HTTPSConnection', return_value=client) as create:
                provider._worker(conn, provider.responses_payload('masked', provider.MODEL))
            self.assertEqual(create.call_args.args, ('api.openai.com',))
            client.request.assert_called_once()
            self.assertEqual(client.request.call_args.args[:2], ('POST', '/v1/responses'))
            self.assertIn(expected, conn.send.call_args.args[0])
            self.assertNotIn('secret', str(conn.send.call_args))
            if status == 200:
                upstream.read.assert_called_once_with(provider.MAX_WIRE_BYTES+1)
            client.close.assert_called_once()


class OpenAIRouteTests(route_tests.GenerationRouteTests):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {'GENERATION_PROVIDER': 'openai', 'OPENAI_ENABLED': 'true',
                                     'OPENAI_API_KEY': 'x'*40, 'OPENAI_DAILY_REQUESTS_PER_TESTER': '2'})
        env.start()
        self.addCleanup(env.stop)

    def test_block_disabled_invalid_and_unauthenticated_never_call_provider(self):
        self.assertEqual(self.post(text='Alice has depression').json()['policy_action'], 'BLOCK')
        with patch.dict(os.environ, {'OPENAI_ENABLED': 'false'}):
            self.assertEqual(self.post().json()['code'], 'GENERATION_DISABLED')
        for fields in [{'model_id': 'arbitrary'}, {'operation_id': 'bad'}]:
            self.assertEqual(self.post(**fields).status_code, 422)
        self.assertEqual(self.client.post('/generate', json={}, headers={'X-API-Key': 'wrong'}).status_code, 401)
        self.generate.assert_not_called()

    def test_dispatch_uses_openai_without_bedrock_fallback(self):
        self.provider.stop()
        with patch('app.openai_provider.generate', return_value={
                'text': '[PERSON_001] attended.', 'metadata': {'input_tokens': 40, 'output_tokens': 10}}) as invoke, patch('app.bedrock.generate') as bedrock:
            result = self.post()
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['model_id'], provider.MODEL)
            self.assertEqual(invoke.call_args.args[0], '[PERSON_001] attended follow-up.')
            bedrock.assert_not_called()
