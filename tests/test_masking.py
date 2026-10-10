import unittest

from app.masking import mask_phi, resolve_overlaps


def entity(start, end, kind="PERSON", score=0.8):
    return {"start": start, "end": end, "entity_type": kind, "score": score}


class MaskingTests(unittest.TestCase):
    def test_clinical_note_with_email_and_mrn_overlaps(self):
        text = (
            "Patient John Smith can be reached at 408-555-1234. "
            "His email is john.smith@example.com and he is being treated for "
            "depression. this patient mrn number is MRN-123324, "
            "and his DOB is 1900-01-01"
        )
        detections = []
        for value, kind, score in [
            ("john.smith@example.com", "EMAIL_ADDRESS", 1.0),
            ("John Smith", "PERSON", 0.85),
            ("MRN-123324", "MEDICAL_RECORD_NUMBER", 0.85),
            ("1900-01-01", "DATE_TIME", 0.85),
            ("john.sm", "URL", 0.5),
            ("example.com", "URL", 0.5),
            ("408-555-1234", "PHONE_NUMBER", 0.4),
            ("123324", "US_DRIVER_LICENSE", 0.01),
        ]:
            start = text.index(value)
            detections.append(entity(start, start + len(value), kind, score))
        self.assertEqual(
            mask_phi(text, detections),
            "Patient [PERSON_001] can be reached at [PHONE_NUMBER_001]. "
            "His email is [EMAIL_ADDRESS_001] and he is being treated for "
            "depression. this patient mrn number is [MEDICAL_RECORD_NUMBER_001], "
            "and his DOB is [DATE_TIME_001]",
        )

    def test_duplicate_span_is_masked_once(self):
        self.assertEqual(
            mask_phi("Alice arrived.", [entity(0, 5), entity(0, 5)]),
            "[PERSON_001] arrived.",
        )

    def test_nested_detections_keep_highest_score(self):
        self.assertEqual(
            mask_phi("MRN: 12345678.", [
                entity(0, 13, "MEDICAL_RECORD_NUMBER"),
                entity(5, 13, "US_BANK_NUMBER", 0.9),
            ]),
            "[US_BANK_NUMBER_001].",
        )

    def test_partial_overlap_keeps_higher_score_span(self):
        self.assertEqual(
            mask_phi("abcdefghij safe", [entity(0, 6), entity(4, 10, score=0.9)]),
            "[PERSON_001] safe",
        )

    def test_chained_overlaps_keep_nonoverlapping_winners(self):
        self.assertEqual(
            mask_phi("abcdefghij safe", [entity(0, 4), entity(3, 7), entity(6, 10)]),
            "[PERSON_001] safe",
        )

    def test_equal_scores_prefer_longer_span(self):
        shorter = entity(2, 5)
        longer = entity(0, 6)
        self.assertEqual(resolve_overlaps([shorter, longer])[0]["end"], longer["end"])

    def test_higher_score_beats_multiple_lower_detections(self):
        winner = entity(2, 8, score=0.9)
        detections = [entity(0, 4), entity(6, 10), winner]
        merged = resolve_overlaps(detections)
        self.assertEqual((merged[0]["start"], merged[0]["end"], merged[0]["score"]), (0, 10, 0.9))
        self.assertEqual(resolve_overlaps(detections[::-1]), merged)

    def test_adjacent_spans_remain_separate(self):
        self.assertEqual(
            mask_phi("AliceBob", [entity(0, 5), entity(5, 8)]),
            "[PERSON_001][PERSON_002]",
        )

    def test_nonoverlapping_spans_preserve_surrounding_text(self):
        self.assertEqual(
            mask_phi("Alice met Bob.", [entity(0, 5), entity(10, 13)]),
            "[PERSON_001] met [PERSON_002].",
        )

    def test_order_does_not_change_result_or_input(self):
        detections = [entity(0, 5, "PERSON"), entity(0, 5, "LOCATION", 0.9)]
        original = [item.copy() for item in detections]
        self.assertEqual(mask_phi("Alice", detections), "[LOCATION_001]")
        self.assertEqual(mask_phi("Alice", detections[::-1]), "[LOCATION_001]")
        self.assertEqual(detections, original)

    def test_no_detections(self):
        self.assertEqual(mask_phi("No identifiers.", []), "No identifiers.")

    def test_invalid_spans_fail_instead_of_corrupting_text(self):
        for start, end in [(-1, 2), (0, 6), (3, 2), (2, 2)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                mask_phi("Alice", [entity(start, end)])


if __name__ == "__main__":
    unittest.main()
