import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.phi_detector import detect_phi, normalized_detection_view
from app.masking import mask_phi_with_mapping, restore_phi
from app.hcs_classifier import classify_hcs
from app.policy_engine import evaluate_policy


class PrivacyHardeningTests(unittest.TestCase):
    def test_real_detector_compatibility_identifiers_round_trip(self):
        for identifier in ['ｊａｎｅ＠ｅｘａｍｐｌｅ．ｃｏｍ', 'ＭＲＮ－１２３３２４', 'oﬃce@example.com']:
            with self.subTest(identifier=identifier):
                note = 'Cafe\u0301: Contact ' + identifier + '.'
                entities = detect_phi(note)
                start = note.index(identifier)
                self.assertTrue(any(e['start'] <= start and e['end'] >= start + len(identifier) for e in entities))
                masked, mapping = mask_phi_with_mapping(note, entities)
                self.assertNotIn(identifier, masked)
                self.assertEqual(restore_phi(masked, mapping), (note, []))

    def test_expansion_and_combining_offsets_preserve_original_detections(self):
        note = 'ﬃ e\u0301 Ａ'
        normalized, spans = normalized_detection_view(note)
        self.assertEqual(normalized, 'ffi é A')
        self.assertEqual(spans[:3], [(0, 1)] * 3)
        self.assertEqual(spans[4], (2, 4))
        original = SimpleNamespace(start=2, end=4, entity_type='PERSON', score=.8)
        expanded = SimpleNamespace(start=1, end=2, entity_type='PERSON', score=.9)
        with patch('app.phi_detector.analyzer.analyze', side_effect=[[original], [expanded]]):
            entities = detect_phi(note)
        self.assertEqual({e['value'] for e in entities}, {'ﬃ', 'e\u0301'})
        masked, mapping = mask_phi_with_mapping(note, entities)
        self.assertEqual(restore_phi(masked, mapping)[0], note)

    def test_sensitive_mentions_block_without_identifiers(self):
        cases = {'depression': 'MENTAL_HEALTH', 'major depressive disorder': 'MENTAL_HEALTH',
                 'mental-health screening': 'MENTAL_HEALTH', 'psychotherapy notes': 'MENTAL_HEALTH',
                 'opioid use disorder': 'SUBSTANCE_USE', 'buprenorphine': 'SUBSTANCE_USE',
                 'contraceptive counseling': 'REPRODUCTIVE_HEALTH', 'pregnancy testing': 'REPRODUCTIVE_HEALTH',
                 'HIV': 'HIV', 'No depression in mouse model': 'MENTAL_HEALTH'}
        for text, expected in cases.items():
            with self.subTest(text=text):
                result = classify_hcs(text, [])
                self.assertIn(expected, result['sensitivity'])
                self.assertEqual(evaluate_policy(**result), 'BLOCK')
        self.assertEqual(evaluate_policy('N', ['MENTAL_HEALTH']), 'BLOCK')

    def test_word_boundaries_and_routine_text(self):
        for text in ['Routine hypertension follow-up', 'The archive contains braids and a shipping manifest.']:
            self.assertEqual(classify_hcs(text, []), {'confidentiality': 'N', 'sensitivity': []})
