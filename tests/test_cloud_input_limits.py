import unittest

from app import bedrock, openai_provider


class CloudInputLimitTests(unittest.TestCase):
    def test_utf8_boundary_for_both_providers(self):
        # Exercise byte limits independently of character counts, without API calls.
        for provider, model, build in (
            ('bedrock', bedrock.MODELS['nova-2-lite'], bedrock.converse_payload),
            ('openai', openai_provider.MODEL, openai_provider.responses_payload),
        ):
            for text in ('a' * 45000, '\u00e9' * 22500, '\u754c' * 15000):
                with self.subTest(provider=provider, bytes=len(text.encode('utf-8'))):
                    payload = build(text, model)
                    sent = (payload['messages'][0]['content'][0]['text']
                            if provider == 'bedrock' else payload['input'][0]['content'])
                    self.assertEqual(sent, text)
                    with self.assertRaises(bedrock.GenerationError) as error:
                        build(text + 'a', model)
                    self.assertEqual(error.exception.code, 'MODEL_INPUT_TOO_LARGE')
                    self.assertEqual(error.exception.status, 422)
