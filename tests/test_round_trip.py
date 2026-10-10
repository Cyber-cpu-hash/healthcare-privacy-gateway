import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from app.main import simulate_request
from app.masking import mask_phi_with_mapping, restore_phi, RestorationLimitExceeded
from app.models import SimulationRequest


def names(text):
    return [
        {"start": start, "end": start + len(word), "entity_type": "PERSON",
         "value": word, "score": 0.9}
        for word in ("Alice", "Bob")
        for start in range(len(text)) if text.startswith(word, start)
    ]


class RoundTripTests(unittest.TestCase):
    def test_large_expansion_rejected_before_substitution(self):
        with patch("app.masking.re.sub") as substitute:
            with self.assertRaises(RestorationLimitExceeded):
                restore_phi("[URL_001]" * 2000, {"[URL_001]": "x" * 16000})
            substitute.assert_not_called()

    def test_restoration_exact_limit_and_one_over(self):
        mapping = {"[PERSON_001]": "\u00e9" * 10000}
        self.assertEqual(len(restore_phi("[PERSON_001]" * 10, mapping)[0]), 100000)
        with self.assertRaises(RestorationLimitExceeded):
            restore_phi("[PERSON_001]" * 10 + "!", mapping)

    def test_budget_counts_unicode_unknown_tokens_and_literal_text(self):
        self.assertEqual(restore_phi("a[PERSON_001][UNKNOWN]z", {"[PERSON_001]": "\U0001f600"}),
                         ("a\U0001f600[UNKNOWN]z", ["[UNKNOWN]"]))
        with self.assertRaises(RestorationLimitExceeded):
            restore_phi("x" * 100001, {})
        self.assertEqual(restore_phi("[PERSON_001]", {"[PERSON_001]": "[OTHER]"}),
                         ("[OTHER]", []))

    def test_repeated_names_reuse_token_and_distinct_names_do_not(self):
        text = "Alice met Bob. Alice called Bob."
        masked, mapping = mask_phi_with_mapping(text, names(text))
        self.assertEqual(masked, "[PERSON_001] met [PERSON_002]. [PERSON_001] called [PERSON_002].")
        self.assertEqual(mapping, {"[PERSON_001]": "Alice", "[PERSON_002]": "Bob"})
        self.assertEqual(restore_phi(masked, mapping), (text, []))

    def test_unknown_and_altered_tokens_are_unchanged_and_flagged(self):
        response = "[PERSON_001] [PERSON_999] [person_001] [PERSON-001]"
        self.assertEqual(
            restore_phi(response, {"[PERSON_001]": "Alice"}),
            ("Alice [PERSON_999] [person_001] [PERSON-001]",
             ["[PERSON_999]", "[person_001]", "[PERSON-001]"]),
        )

    def test_restoration_is_not_recursive(self):
        self.assertEqual(
            restore_phi("[PERSON_001] [PERSON_002]", {
                "[PERSON_001]": "[PERSON_002]", "[PERSON_002]": "Bob",
            }),
            ("[PERSON_002] Bob", []),
        )

    def test_literal_placeholder_does_not_collide(self):
        text = "[PERSON_001] Alice"
        masked, mapping = mask_phi_with_mapping(text, names(text))
        self.assertEqual(masked, "[PERSON_001] [PERSON_002]")
        self.assertEqual(restore_phi(masked, mapping), (text, ["[PERSON_001]"]))

    def test_entity_type_is_part_of_reuse_key(self):
        detections = names("Alice Alice")
        detections[1]["entity_type"] = "LOCATION"
        masked, mapping = mask_phi_with_mapping("Alice Alice", detections)
        self.assertEqual(masked, "[PERSON_001] [LOCATION_001]")
        self.assertEqual(len(mapping), 2)

    @patch("app.main.detect_phi", side_effect=names)
    def test_simulation_restores_custom_response_without_exposing_mapping(self, _):
        result = simulate_request(SimulationRequest(
            text="Alice called Alice.", simulated_response="Contact [PERSON_001].",
        ))
        self.assertEqual(result.masked_text, "[PERSON_001] called [PERSON_001].")
        self.assertEqual(result.restored_text, "Contact Alice.")
        self.assertEqual(result.policy_action, "MASK")
        self.assertNotIn("mapping", result.model_dump())

    @patch("app.main.detect_phi", side_effect=names)
    def test_block_does_not_restore(self, _):
        with patch("app.main.restore_phi") as restore:
            result = simulate_request(SimulationRequest(text="Alice has depression."))
        self.assertEqual(result.policy_action, "BLOCK")
        self.assertIsNone(result.simulated_response)
        self.assertIsNone(result.restored_text)
        restore.assert_not_called()

    @patch("app.main.detect_phi", side_effect=names)
    def test_allow_and_empty_response(self, _):
        result = simulate_request(SimulationRequest(text="Routine follow-up."))
        self.assertEqual(result.policy_action, "ALLOW")
        self.assertEqual(result.restored_text, "Routine follow-up.")
        result = simulate_request(SimulationRequest(text="Alice", simulated_response=""))
        self.assertEqual(result.restored_text, "")

    @patch("app.main.detect_phi", side_effect=names)
    def test_mapping_cleared_on_success_block_and_failure(self, _):
        for text, fail in [("Alice", False), ("Alice has depression.", False), ("Alice", True)]:
            with self.subTest(text=text, fail=fail):
                masked, mapping = mask_phi_with_mapping(text, names(text))
                with patch("app.main.mask_phi_with_mapping", return_value=(masked, mapping)):
                    if fail:
                        with patch("app.main.restore_phi", side_effect=RuntimeError("test")):
                            with self.assertRaises(RuntimeError):
                                simulate_request(SimulationRequest(text=text))
                    else:
                        simulate_request(SimulationRequest(text=text))
                self.assertEqual(mapping, {})

    @patch("app.main.detect_phi", side_effect=names)
    def test_concurrent_requests_have_independent_mappings(self, _):
        barrier = Barrier(2)

        def synchronized_restore(text, mapping):
            barrier.wait(timeout=10)
            return restore_phi(text, mapping)

        def run(name):
            return simulate_request(SimulationRequest(text=name)).restored_text

        with patch("app.main.restore_phi", side_effect=synchronized_restore):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(run, ["Alice", "Bob"]))
        self.assertEqual(results, ["Alice", "Bob"])


if __name__ == "__main__":
    unittest.main()
