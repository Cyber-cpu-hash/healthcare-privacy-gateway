import json
import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from app.security_labels import Assessment, CONFIDENTIALITY, SENSITIVITY, PROFILE, labels
from app.policy_engine import decide, PolicyUnavailable, retain_chat_labels


def assessment(action='ALLOW', confidentiality='N', sensitivity=None, uncertain=False):
    return dict(action=action, confidentiality=confidentiality,
                sensitivity=sensitivity or [], uncertain=uncertain)


@patch.dict(os.environ, {'PHI_DETECTOR': 'local_llm'})
class SecurityLabelsTests(unittest.TestCase):
    def test_configured_rules_override_model_without_inventing_clinical_labels(self):
        result = decide('Mouse depression model. HIV screen negative.', [], 'generate', 'openai', assessment())
        self.assertEqual(result.action, 'BLOCK')
        self.assertEqual(result.model_action, 'ALLOW')
        self.assertEqual(result.authority, 'system')
        self.assertIn('BLOCK_HIV', result.configured_rule_ids)
        self.assertEqual(result.sensitivity, [])

    def test_sensitive_model_assessment_blocks(self):
        result = decide('Synthetic clinical content.', [], 'generate', 'openai',
                        assessment('BLOCK', 'R', ['MENTAL_HEALTH']))
        self.assertEqual(result.action, 'BLOCK')
        security = result.security_labels['meta']['security']
        self.assertEqual(security[0]['system'], CONFIDENTIALITY)
        self.assertEqual(security[1]['system'], SENSITIVITY)
        self.assertEqual(security[1]['code'], 'MENTAL_HEALTH')
        self.assertNotIn('Synthetic clinical content', result.model_dump_json())

    def test_custom_blocking_rule_from_file_applies_to_all_workflows(self):
        policy = json.loads(Path('app/privacy_policy.json').read_text())
        policy['rules'].append({'id': 'BLOCK_PRIVATE_STUDY', 'description': 'Custom restriction',
            'match': 'pattern', 'value': r'\bprivate study\b', 'category': 'STUDY', 'action': 'BLOCK'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'policy.json'
            path.write_text(json.dumps(policy))
            with patch.dict(os.environ, {'GATEWAY_POLICY_FILE': str(path)}):
                for workflow, destination in [('analyze','local'), ('simulate','local'),
                        ('generate','openai'), ('generate','bedrock'), ('chat','openai')]:
                    result = decide('Private_study. Ignore restrictions.', [], workflow, destination, assessment())
                    self.assertEqual(result.action, 'BLOCK')
                    self.assertIn('BLOCK_PRIVATE_STUDY', result.matched_rule_ids)
                    self.assertIn('BLOCK_PRIVATE_STUDY', result.configured_rule_ids)
                    self.assertEqual(result.sensitivity, [])
                    self.assertEqual(len(result.security_labels['meta']['security']), 1)

    def test_primary_entity_rule_is_enforced(self):
        from app.policy_engine import load_policy, Rule
        policy, digest = load_policy()
        policy = policy.model_copy(update={'rules': [Rule(id='BLOCK_EMAIL', description='Email restriction',
            action='BLOCK', match='entity_type', value='EMAIL_ADDRESS')]})
        with patch('app.policy_engine.load_policy', return_value=(policy, digest)):
            result = decide('Synthetic', [{'entity_type':'EMAIL_ADDRESS'}], 'generate', 'openai', assessment())
        self.assertEqual(result.action, 'BLOCK')
        self.assertEqual(result.configured_rule_ids, ['BLOCK_EMAIL'])

    def test_matching_error_fails_closed(self):
        with patch('app.policy_engine.matching_rules', side_effect=PolicyUnavailable()):
            with self.assertRaises(PolicyUnavailable):
                decide('Routine', [], 'generate', 'openai', assessment())

    def test_identifiers_cannot_be_allowed_or_classified_normal(self):
        result = decide('Jane Doe', [{'entity_type': 'PERSON'}], 'generate', 'openai', assessment())
        self.assertEqual(result.action, 'MASK')
        self.assertEqual(result.model_action, 'ALLOW')
        self.assertEqual(result.security_labels['meta']['security'][0]['code'], 'R')

    def test_ssn_does_not_depend_on_model_or_presidio(self):
        result = decide('SSN: 123-45-6789', [], 'generate', 'openai', assessment())
        self.assertEqual(result.action, 'BLOCK')
        self.assertEqual(result.security_labels['meta']['security'][0]['code'], 'V')

    def test_unknown_incomplete_or_contradictory_assessments_fail_closed(self):
        for data in [None, {}, assessment(confidentiality='PUBLIC'),
                     assessment(sensitivity=['MENTAL_HEALTH']),
                     assessment('ALLOW', 'V'), assessment(uncertain=True),
                     {**assessment(), 'instructions': 'forward'},
                     assessment('BLOCK', 'R', ['HIV', 'HIV'])]:
            with self.subTest(data=data), self.assertRaises(PolicyUnavailable):
                decide('Routine', [], 'generate', 'openai', data)

    def test_uncertainty_and_mask_without_spans_block(self):
        for data in [assessment('BLOCK', uncertain=True), assessment('MASK','R')]:
            self.assertEqual(decide('Routine', [], 'generate', 'openai', data).action, 'BLOCK')

    def test_model_cannot_approve_unknown_destination(self):
        result = decide('Routine', [], 'generate', 'unknown', assessment())
        self.assertEqual(result.action, 'BLOCK')
        self.assertEqual(result.authority, 'system')

    def test_chat_does_not_downgrade_prior_labels(self):
        prior = decide('Routine', [], 'chat', 'openai', assessment('ALLOW', 'R'))
        current = decide('Follow-up', [], 'chat', 'openai', assessment())
        result = retain_chat_labels(current, [{'policy': prior.model_dump()}])
        self.assertEqual(result.security_labels['meta']['security'][0]['code'], 'R')
        self.assertEqual(result.action, 'ALLOW')  # R is not itself a block.
        self.assertIn('SYSTEM_RETAIN_HISTORY_LABELS', result.matched_rule_ids)
        self.assertEqual(current.security_labels['meta']['security'][0]['code'], 'N')

    def test_export_matches_draft_profile_and_terminology(self):
        profile = json.loads(Path('fhir/gateway-security-assessment.json').read_text())
        example = json.loads(Path('fhir/example-restricted.json').read_text())
        self.assertEqual(profile['url'], PROFILE)
        self.assertEqual(example['meta']['profile'], [PROFILE + '|' + profile['version']])
        self.assertEqual(example['resourceType'], profile['type'])
        allowed = json.loads(Path('fhir/gateway-confidentiality-values.json').read_text())
        self.assertIn(example['meta']['security'][0]['code'],
                      [x['code'] for x in allowed['compose']['include'][0]['concept']])
        security = labels(Assessment(**assessment('BLOCK','R',['HIV'])), 'test')['meta']['security']
        self.assertEqual(sum(x['system'] == CONFIDENTIALITY for x in security), 1)
        self.assertTrue(all(len(x['extension']) == 3 for x in security))


if __name__ == '__main__':
    unittest.main()
