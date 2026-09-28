"""Policy LLM advisor tests. No model or network is needed: calls are mocked."""

import json
import os
import unittest
from unittest.mock import patch

from app import policy_llm
from app.policy_llm import (
    Advice, PolicyLLMError, Settings, get_advice, parse_reply, require_loopback, stricter,
)

ON = Settings(enabled=True, url="http://127.0.0.1:11434", model="qwen3:8b", timeout=5)
OFF = Settings(enabled=False, url="http://127.0.0.1:11434", model="qwen3:8b", timeout=5)


def ollama_reply(action="BLOCK", categories=("MENTAL_HEALTH",), reason="Mentions depression."):
    return {"message": {"role": "assistant", "content": json.dumps(
        {"action": action, "categories": list(categories), "reason": reason})}}


class StricterTests(unittest.TestCase):
    def test_llm_can_escalate(self):
        self.assertEqual(stricter("ALLOW", Advice("MASK")), "MASK")
        self.assertEqual(stricter("MASK", Advice("BLOCK")), "BLOCK")

    def test_llm_can_never_loosen(self):
        self.assertEqual(stricter("BLOCK", Advice("ALLOW")), "BLOCK")
        self.assertEqual(stricter("MASK", Advice("ALLOW")), "MASK")

    def test_disabled_keeps_rules_action(self):
        self.assertEqual(stricter("ALLOW", None), "ALLOW")


class SettingsTests(unittest.TestCase):
    def test_off_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(policy_llm.load_settings().enabled)
            self.assertIsNone(get_advice("Patient reports anxiety."))

    def test_enabled_values(self):
        for value in ("1", "true", "YES"):
            with patch.dict(os.environ, {"POLICY_LLM_ENABLED": value}, clear=True):
                self.assertTrue(policy_llm.load_settings().enabled)

    def test_bad_timeout_falls_back_to_default(self):
        with patch.dict(os.environ, {"POLICY_LLM_TIMEOUT": "soon"}, clear=True):
            self.assertEqual(policy_llm.load_settings().timeout, policy_llm.DEFAULT_TIMEOUT)


class LoopbackTests(unittest.TestCase):
    def test_loopback_addresses_are_allowed(self):
        for url in ("http://127.0.0.1:11434", "http://localhost:11434", "http://[::1]:11434"):
            require_loopback(url)

    def test_remote_addresses_are_refused(self):
        for url in ("http://10.0.0.5:11434", "http://ollama.com", "https://127.0.0.1.evil.com",
                    "https://127.0.0.1:11434", "ftp://localhost"):
            with self.subTest(url=url), self.assertRaises(PolicyLLMError):
                require_loopback(url)

    def test_remote_url_fails_closed_without_any_request(self):
        remote = Settings(enabled=True, url="http://10.0.0.5:11434", model="m", timeout=5)
        with patch.object(policy_llm, "_post_json") as post:
            advice = get_advice("note", remote)
        post.assert_not_called()
        self.assertEqual(advice.action, "BLOCK")
        self.assertTrue(advice.failed_closed)


class ReplyParsingTests(unittest.TestCase):
    def test_valid_reply(self):
        advice = parse_reply('{"action":"MASK","categories":[],"reason":"Has a name."}')
        self.assertEqual(advice, Advice("MASK", [], "Has a name."))

    def test_malformed_replies_raise(self):
        for content in ("not json", "[]", '{"action":"maybe"}', '{"categories":[]}',
                        '{"action":"ALLOW","categories":"none"}', '{"action":"ALLOW","reason":7}', None):
            with self.subTest(content=content), self.assertRaises(PolicyLLMError):
                parse_reply(content)

    def test_category_with_softer_action_is_escalated_to_block(self):
        # Seen in Omar's first practice run: SUBSTANCE_USE reported but MASK chosen.
        advice = parse_reply('{"action":"MASK","categories":["SUBSTANCE_USE"],"reason":"Use disorder."}')
        self.assertEqual(advice.action, "BLOCK")
        self.assertEqual(advice.categories, ["SUBSTANCE_USE"])
        self.assertTrue(advice.reason.startswith("Escalated"))

    def test_schema_limits_categories_to_known_codes(self):
        items = policy_llm.RESPONSE_SCHEMA["properties"]["categories"]["items"]
        self.assertEqual(items["enum"], list(policy_llm.BLOCK_CATEGORIES))

    def test_prompt_defines_identifiers_narrowly(self):
        # Seen in practice run 2: pregnancy status and a denial were called "identifiers".
        prompt = policy_llm.SYSTEM_PROMPT
        self.assertIn("pregnancy status are NOT identifiers", prompt)
        self.assertIn("pregnant", prompt)

    def test_long_reason_is_trimmed(self):
        advice = parse_reply(json.dumps({"action": "ALLOW", "categories": [], "reason": "x" * 1000}))
        self.assertEqual(len(advice.reason), 300)


class GetAdviceTests(unittest.TestCase):
    def test_sends_note_to_local_chat_endpoint_with_safe_options(self):
        with patch.object(policy_llm, "_post_json", return_value=ollama_reply()) as post:
            advice = get_advice("Patient reports depression.", ON)
        self.assertEqual(advice.action, "BLOCK")
        self.assertEqual(advice.categories, ["MENTAL_HEALTH"])
        url, body, timeout = post.call_args.args
        self.assertEqual(url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(body["model"], "qwen3:8b")
        self.assertFalse(body["stream"])
        self.assertFalse(body["think"])
        self.assertEqual(body["options"]["temperature"], 0)
        self.assertEqual(body["messages"][-1]["content"], "Patient reports depression.")

    def test_every_failure_fails_closed_to_block(self):
        failures = [
            PolicyLLMError("Policy LLM request failed"),  # server down / timeout
            {"unexpected": "shape"},                       # missing message
            {"message": {"content": "sure, ALLOW"}},       # not JSON
        ]
        for failure in failures:
            kwargs = {"side_effect": failure} if isinstance(failure, Exception) else {"return_value": failure}
            with self.subTest(failure=failure), patch.object(policy_llm, "_post_json", **kwargs):
                advice = get_advice("note", ON)
            self.assertEqual(advice.action, "BLOCK")
            self.assertTrue(advice.failed_closed)

    def test_disabled_makes_no_request(self):
        with patch.object(policy_llm, "_post_json") as post:
            self.assertIsNone(get_advice("note", OFF))
        post.assert_not_called()

    def test_connection_refused_is_sanitized(self):
        # Nothing listens on this port: a real request that must fail safely.
        closed = Settings(enabled=True, url="http://127.0.0.1:9", model="m", timeout=1)
        advice = get_advice("Patient John Smith", closed)
        self.assertEqual(advice.action, "BLOCK")
        self.assertNotIn("John", advice.reason)


class GatewayIntegrationTests(unittest.TestCase):
    """The /analyze and /simulate handlers use the advisor (called directly, no DB)."""

    def setUp(self):
        from app import main
        self.main = main
        self.detector = patch("app.main.detect_phi", return_value=[])
        self.detector.start()

    def tearDown(self):
        self.detector.stop()

    def test_analyze_escalates_when_llm_says_block(self):
        from app.models import ClinicalRequest
        with patch("app.main.get_advice", return_value=Advice("BLOCK", ["MENTAL_HEALTH"], "SI noted.")):
            result = self.main.analyze_request(ClinicalRequest(text="Pt endorses SI."))
        self.assertEqual(result.policy_action, "BLOCK")
        self.assertEqual(result.llm_action, "BLOCK")
        self.assertEqual(result.llm_categories, ["MENTAL_HEALTH"])

    def test_analyze_unchanged_when_disabled(self):
        from app.models import ClinicalRequest
        with patch.dict(os.environ, {}, clear=True):
            result = self.main.analyze_request(ClinicalRequest(text="Routine follow-up."))
        self.assertEqual(result.policy_action, "ALLOW")
        self.assertIsNone(result.llm_action)

    def test_simulate_block_from_llm_returns_nothing_restored(self):
        from app.models import SimulationRequest
        with patch("app.main.get_advice", return_value=Advice("BLOCK")):
            result = self.main.simulate_request(SimulationRequest(text="Pt on PrEP."))
        self.assertEqual(result.policy_action, "BLOCK")
        self.assertIsNone(result.restored_text)


if __name__ == "__main__":
    unittest.main()
