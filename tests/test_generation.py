import json
import os
import unittest
from dataclasses import asdict
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.audit import PostgresAuditStore, AuditUnavailable
from app.bedrock import BedrockSettings, GenerationError, MODELS, converse_payload, invoke, generate
from app.hcs_classifier import classify_hcs
from app.main import app
from app.masking import mask_phi_with_mapping, resolve_overlaps, restore_phi
from app.models import ClinicalRequest
from app.request_limits import RequestLimiter


def detection(text):
    return [{"start": 0, "end": 5, "entity_type": "PERSON", "score": .9}] if text.startswith("Alice") else []


class PrivacyRegressionTests(unittest.TestCase):
    def test_evaluation_corpus_is_forty_unique_synthetic_cases(self):
        from evaluation.synthetic_notes import cases
        notes = cases()
        self.assertEqual(len(notes), 40)
        self.assertEqual(len({case["text"] for case in notes}), 40)
        self.assertEqual(sum(case["expected_block"] for case in notes), 4)

    def test_ssn_never_downgraded_by_mrn_or_overlap(self):
        entities = [{"entity_type": kind} for kind in ["US_SSN", "MEDICAL_RECORD_NUMBER"]]
        self.assertEqual(classify_hcs("routine", entities)["confidentiality"], "V")
        overlap = resolve_overlaps([
            {"entity_type": "US_SSN", "start": 0, "end": 9, "score": .5},
            {"entity_type": "MEDICAL_RECORD_NUMBER", "start": 0, "end": 9, "score": .9},
        ])
        self.assertEqual(classify_hcs("123456789", overlap)["confidentiality"], "V")

    def test_overlapping_names_preserve_full_coverage_and_round_trip(self):
        entities = [
            {"entity_type": "PERSON", "start": 0, "end": 11, "score": .5},
            {"entity_type": "PERSON", "start": 6, "end": 11, "score": .9},
        ]
        masked, mapping = mask_phi_with_mapping("Alice Smith arrived", entities)
        self.assertEqual(masked, "[PERSON_001] arrived")
        self.assertEqual(restore_phi(masked, mapping)[0], "Alice Smith arrived")

    def test_format_characters_rejected_without_changing_offsets(self):
        for char in ["\u200b", "\u200c", "\u200d", "\ufeff", "\u202e", "\u00ad",
                     "\ufe0f", "\u034f", "\U000e0100", "\u115f", "\u3164"]:
            with self.assertRaises(ValidationError):
                ClinicalRequest(text="Alice has dep" + char + "ression")

    def test_compatibility_letters_classify_without_changing_original_text(self):
        from app.policy_engine import evaluate_policy
        note = "Alice has \uff44\uff45\uff50\uff52\uff45\uff53\uff53\uff49\uff4f\uff4e."
        validated = ClinicalRequest(text=note)
        entities = detection(validated.text)
        hcs = classify_hcs(validated.text, entities)
        self.assertEqual(evaluate_policy(hcs['confidentiality'], hcs['sensitivity']), 'BLOCK')
        masked, mapping = mask_phi_with_mapping(validated.text, entities)
        self.assertEqual(validated.text, note)
        self.assertEqual(restore_phi(masked, mapping)[0], note)
        accented = "Jose\u0301 李: 5 µg\n\tRoutine follow-up."
        self.assertEqual(ClinicalRequest(text=accented).text, accented)


def sdk_response(text="[PERSON_001] attended follow-up.", reason="end_turn"):
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "usage": {"inputTokens": 100, "outputTokens": 15, "totalTokens": 115},
            "stopReason": reason, "ResponseMetadata": {"RequestId": str(uuid4())}}


class AdapterTests(unittest.TestCase):
    def test_disabled_by_default_and_allowlisted_models(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(GenerationError) as error:
            BedrockSettings.from_environment()
        self.assertEqual(error.exception.code, "GENERATION_DISABLED")
        with patch.dict(os.environ, {"BEDROCK_ENABLED": "true", "BEDROCK_MODEL": "arbitrary"}):
            with self.assertRaises(GenerationError):
                BedrockSettings.from_environment()

    def test_payload_and_sdk_contract(self):
        import boto3
        from botocore.stub import Stubber
        client = boto3.client("bedrock-runtime", region_name="us-west-2",
                              aws_access_key_id="testing", aws_secret_access_key="testing")
        for model in MODELS.values():
            payload = converse_payload("[PERSON_001] attended follow-up.", model)
            self.assertNotIn("toolConfig", payload)
            self.assertEqual(payload["inferenceConfig"]["maxTokens"], 512)
            response = sdk_response()
            response["metrics"] = {"latencyMs": 20}
            with Stubber(client) as stub:
                stub.add_response("converse", response, payload)
                result = invoke(client, payload)
                self.assertEqual(result["metadata"]["input_tokens"], 100)
                stub.assert_no_pending_responses()

    def test_response_contract_rejects_incomplete_tools_and_oversize(self):
        for response in [sdk_response(reason="max_tokens"), sdk_response("x" * 20001), sdk_response("")]:
            result = invoke(MagicMock(converse=MagicMock(return_value=response)), converse_payload("note", MODELS["nova-2-lite"]))
            self.assertIn("error", result)
            self.assertNotIn("text", result)
        response = sdk_response()
        response["output"]["message"]["content"] = [{"toolUse": {"name": "exec"}}]
        self.assertIn("error", invoke(MagicMock(converse=MagicMock(return_value=response)), converse_payload("note", MODELS["nova-2-lite"])))

    def test_local_deadline_override_does_not_extend_cloud_default(self):
        from app.bedrock import run_worker
        for options, expected in [({}, 25), ({'deadline_seconds': 120}, 120)]:
            context = MagicMock()
            reader, writer = MagicMock(), MagicMock()
            context.Pipe.return_value = reader, writer
            reader.poll.return_value = False
            with patch('app.bedrock.multiprocessing.get_context', return_value=context):
                with self.assertRaises(GenerationError):
                    run_worker({}, MagicMock(), **options)
            reader.poll.assert_called_once_with(expected)
            context.Process.return_value.terminate.assert_called_once()
            reader.close.assert_called_once()

    def test_provider_deadline_terminates_worker(self):
        context = MagicMock()
        reader, writer = MagicMock(), MagicMock()
        context.Pipe.return_value = reader, writer
        reader.poll.return_value = False
        with patch("app.bedrock.multiprocessing.get_context", return_value=context):
            with self.assertRaises(GenerationError) as error:
                generate("note", BedrockSettings(MODELS["nova-2-lite"]))
        self.assertEqual(error.exception.code, "MODEL_TIMEOUT")
        context.Process.return_value.terminate.assert_called_once()
        reader.close.assert_called_once()

    def test_worker_config_disables_retries_and_sanitizes_exceptions(self):
        from app.bedrock import _worker
        connection = MagicMock()
        with patch("boto3.client", side_effect=RuntimeError("SECRET")) as client:
            _worker(connection, converse_payload("note", MODELS["nova-2-lite"]))
        self.assertEqual(client.call_args.kwargs["region_name"], "us-west-2")
        self.assertEqual(client.call_args.kwargs["config"].retries["total_max_attempts"], 1)
        self.assertNotIn("SECRET", str(connection.send.call_args))
        connection.close.assert_called_once()


class FakePostgres(PostgresAuditStore):
    def __init__(self):
        self.events, self.operations = [], set()
        self.fail_final = False

    def write(self, event):
        if self.fail_final and event.event_type != "started":
            raise AuditUnavailable()
        self.events.append(event)

    def generation_eligibility(self, tester, operation, daily):
        if (tester, operation) in self.operations:
            return 'duplicate'
        if sum(t == tester for t, _ in self.operations) >= daily:
            return 'budget'
        return 'eligible'

    def reserve_generation(self, tester, operation, request, daily):
        if (tester, operation) in self.operations:
            return "duplicate"
        if sum(t == tester for t, _ in self.operations) >= daily:
            return "budget"
        self.operations.add((tester, operation))
        return "reserved"


class GenerationRouteTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"GATEWAY_API_KEYS": json.dumps({"tester": "k" * 40}),
            "BEDROCK_ENABLED": "true", "BEDROCK_MODEL": "nova-2-lite", "BEDROCK_DAILY_REQUESTS_PER_TESTER": "2", "AUDIT_EXECUTION_SOURCE": "unit_test"})
        self.env.start()
        self.addCleanup(self.env.stop)
        old_store, old_limiter = app.state.audit_store, app.state.request_limiter
        self.addCleanup(setattr, app.state, "audit_store", old_store)
        self.addCleanup(setattr, app.state, "request_limiter", old_limiter)
        self.store = app.state.audit_store = FakePostgres()
        app.state.request_limiter = RequestLimiter(requests_per_minute=100)
        self.client = TestClient(app, headers={"X-API-Key": "k" * 40})
        self.addCleanup(self.client.close)
        detector = patch("app.main.detect_phi", side_effect=detection)
        detector.start()
        self.addCleanup(detector.stop)
        self.provider = patch("app.main.generate", return_value={"text": "[PERSON_001] attended follow-up.",
            "metadata": {"model_id": MODELS["nova-2-lite"], "input_tokens": 100, "output_tokens": 15}})
        self.generate = self.provider.start()
        self.addCleanup(self.provider.stop)
        from app.privacy_advisor import PrivacyAdvisory, Labels
        reviewer = patch('app.main.review_privacy', return_value=PrivacyAdvisory(status='complete', labels=Labels(
            subject_type='human', original_reviewed=True, masked_reviewed=True, sensitive_domains=[], residual_identifiers=False, uncertain=False)))
        self.reviewer = reviewer.start()
        self.addCleanup(reviewer.stop)

    def test_duplicate_and_budget_skip_local_inference(self):
        operation = str(uuid4())
        self.assertEqual(self.post(operation_id=operation).status_code, 200)
        self.reviewer.reset_mock()
        self.assertEqual(self.post(operation_id=operation).status_code, 409)
        self.reviewer.assert_not_called()
        self.assertEqual(self.post().status_code, 200)
        self.reviewer.reset_mock()
        self.assertEqual(self.post().status_code, 429)
        self.reviewer.assert_not_called()
        self.assertEqual(self.generate.call_count, 2)

    def test_final_reservation_remains_authoritative_after_early_check(self):
        for reservation, status in [('duplicate', 409), ('budget', 429), ('invalid', 503)]:
            with patch.object(self.store, 'reserve_generation', return_value=reservation):
                self.assertEqual(self.post().status_code, status)
        self.generate.assert_not_called()
        with patch.object(self.store, 'generation_eligibility', side_effect=AuditUnavailable()):
            self.reviewer.reset_mock()
            self.assertEqual(self.post().status_code, 503)
            self.reviewer.assert_not_called()

    def test_local_advisory_never_changes_routing(self):
        from app.privacy_advisor import PrivacyAdvisory, Labels
        clean = dict(subject_type='human', original_reviewed=True, masked_reviewed=True, sensitive_domains=[], residual_identifiers=False, uncertain=False)
        for status in ['busy', 'unavailable', 'input_too_long']:
            self.store.operations.clear()
            self.reviewer.return_value = PrivacyAdvisory(status=status)
            response = self.post()
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['policy_action'], 'MASK')
            self.assertEqual(response.json()['privacy_advisory']['mode'], 'advisory')
        for change in [{'uncertain': True}, {'residual_identifiers': True}, {'sensitive_domains': ['mental_health']}]:
            self.store.operations.clear()
            self.reviewer.return_value = PrivacyAdvisory(status='complete', labels=Labels(**{**clean, **change}))
            response = self.post()
            self.assertEqual(response.json()['policy_action'], 'MASK')
            self.assertEqual(self.store.events[-1].model_metadata['privacy_advisory'], response.json()['privacy_advisory'])
        self.assertEqual(self.generate.call_count, 6)
        self.store.operations.clear()
        self.generate.return_value['text'] = 'Routine follow-up.'
        response = self.post(text='Routine follow-up.')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['policy_action'], 'ALLOW')
        self.reviewer.reset_mock()
        self.assertEqual(self.post(text='depression').json()['policy_action'], 'BLOCK')
        self.reviewer.assert_not_called()
        self.assertEqual(self.generate.call_count, 7)

    def post(self, **fields):
        return self.client.post("/generate", json={"text": "Alice attended follow-up.", "operation_id": str(uuid4()), **fields})

    def test_only_masked_text_leaves_and_logs_are_metadata_only(self):
        mapping = {"[PERSON_001]": "Alice"}
        with patch("app.main.mask_phi_with_mapping", return_value=("[PERSON_001] attended follow-up.", mapping)):
            response = self.post(research_project="PRIVATE_PROJECT")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["restored_text"], "Alice attended follow-up.")
        self.assertEqual(self.generate.call_args.args[0], "[PERSON_001] attended follow-up.")
        self.assertEqual(mapping, {})
        logs = json.dumps([asdict(event) for event in self.store.events], default=str)
        for secret in ["Alice", "PRIVATE_PROJECT", "[PERSON_001]", "k" * 40]:
            self.assertNotIn(secret, logs)
        self.assertEqual(self.store.events[-1].model_metadata["input_tokens"], 100)

    def test_block_disabled_invalid_and_unauthenticated_never_call_provider(self):
        self.assertEqual(self.post(text="Alice has depression").json()["policy_action"], "BLOCK")
        for text in ["The patient has depression", "Major depressive disorder",
                     "Contraceptive counseling", "Opioid use disorder",
                     "Patient is HIV_positive.", "SUBSTANCE_USE_DISORDER",
                     "mental\u203fhealth"]:
            response = self.post(text=text)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["policy_action"], "BLOCK")
        with patch.dict(os.environ, {"BEDROCK_ENABLED": "false"}):
            self.assertEqual(self.post().json()["code"], "GENERATION_DISABLED")
        for fields in [{"text": "dep\u200bression"}, {"model_id": "arbitrary"}, {"operation_id": "bad"}]:
            self.assertEqual(self.post(**fields).status_code, 422)
        self.assertEqual(self.client.post("/generate", json={}, headers={"X-API-Key": "wrong"}).status_code, 401)
        self.generate.assert_not_called()
        self.assertFalse(self.store.operations)

    def test_policy_failure_never_calls_provider_and_is_audited(self):
        from app.policy_engine import PolicyUnavailable
        with patch('app.policy_engine.load_policy', side_effect=PolicyUnavailable()):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['code'], 'POLICY_UNAVAILABLE')
        self.generate.assert_not_called()
        self.assertFalse(self.store.operations)
        self.assertEqual(self.store.events[-1].error_code, 'POLICY_UNAVAILABLE')
        self.assertEqual(self.store.events[-1].policy_action, 'BLOCK')

    def test_policy_metadata_survives_provider_metadata(self):
        response = self.post()
        self.assertEqual(response.status_code, 200)
        metadata = self.store.events[-1].model_metadata
        self.assertEqual(metadata['policy'], response.json()['policy'])
        self.assertEqual(metadata['policy']['action'], 'MASK')
        self.assertIn('SYSTEM_MASK_IDENTIFIERS', metadata['policy']['matched_rule_ids'])
        self.assertIn('model_id', metadata)
        self.assertNotIn('Alice', json.dumps(metadata))

    def test_reservation_prevents_retries_even_after_final_audit_failure(self):
        operation = str(uuid4())
        self.store.fail_final = True
        self.assertEqual(self.post(operation_id=operation).status_code, 503)
        self.store.fail_final = False
        response = self.post(operation_id=operation)
        self.assertEqual(response.status_code, 409)
        self.generate.assert_called_once()

    def test_budget_audit_outage_and_unknown_placeholders(self):
        self.generate.return_value["text"] = "[PERSON_999]"
        self.assertEqual(self.post().json()["code"], "MODEL_UNKNOWN_PLACEHOLDERS")
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.post().status_code, 429)
        self.assertEqual(self.generate.call_count, 2)
        with patch.object(self.store, "generation_eligibility", side_effect=AuditUnavailable()):
            self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.generate.call_count, 2)

    def test_limits_cover_generation_and_release_capacity(self):
        app.state.request_limiter = RequestLimiter(max_body_bytes=100)
        self.assertEqual(self.post(text="x" * 200).status_code, 413)
        self.generate.assert_not_called()
        self.assertEqual(app.state.request_limiter._active, 0)

    def test_failure_clears_mapping_and_cannot_be_retried(self):
        operation = str(uuid4())
        mapping = {"[PERSON_001]": "Alice"}
        self.generate.side_effect = GenerationError("MODEL_TIMEOUT", 504)
        with patch("app.main.mask_phi_with_mapping", return_value=("[PERSON_001]", mapping)):
            self.assertEqual(self.post(operation_id=operation).status_code, 504)
        self.assertEqual(mapping, {})
        self.assertEqual(self.post(operation_id=operation).status_code, 409)
        self.generate.assert_called_once()

    def test_malformed_model_markers_fail_closed_and_clear_mapping(self):
        for marker in ['[PERSON_999', 'PERSON_999', '[PERSON_001\n]',
                       '[[PERSON_001]]', 'person-001', '\uff3bPERSON_001\uff3d']:
            with self.subTest(marker=marker):
                self.store.operations.clear()
                mapping = {'[PERSON_001]': 'Alice'}
                self.generate.return_value['text'] = 'Follow up with ' + marker
                with patch('app.main.mask_phi_with_mapping', return_value=('[PERSON_001]', mapping)):
                    response = self.post()
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.json()['code'], 'MODEL_UNKNOWN_PLACEHOLDERS')
                self.assertNotIn('Alice', response.text)
                self.assertEqual(mapping, {})

    def test_unicode_policy_regressions_never_invoke_provider(self):
        for marker in ['\ufe0f', '\u034f', '\U000e0100']:
            self.assertEqual(self.post(text='Alice has dep' + marker + 'ression').status_code, 422)
        response = self.post(text='Alice has \uff44\uff45\uff50\uff52\uff45\uff53\uff53\uff49\uff4f\uff4e')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['policy_action'], 'BLOCK')
        self.generate.assert_not_called()

    def test_postgres_required_and_rate_capacity_apply(self):
        from app.audit import DisabledAuditStore
        app.state.audit_store = DisabledAuditStore()
        self.assertEqual(self.post().json()["code"], "GENERATION_REQUIRES_POSTGRES")
        app.state.audit_store = self.store
        app.state.request_limiter = RequestLimiter(requests_per_minute=1)
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.post().status_code, 429)
        app.state.request_limiter = RequestLimiter()
        app.state.request_limiter._active = 2
        self.assertEqual(self.post().status_code, 503)
        self.generate.assert_called_once()


@unittest.skipUnless(os.environ.get("AUDIT_TEST_DATABASE_URL"), "Requires disposable PostgreSQL database")
class ReservationIntegrationTests(unittest.TestCase):
    def test_concurrent_budget_duplicate_and_restart(self):
        from concurrent.futures import ThreadPoolExecutor
        import psycopg
        database = os.environ["AUDIT_TEST_DATABASE_URL"]
        tester = "reservation-test-" + str(uuid4())
        operation = uuid4()
        with patch.dict(os.environ, {"DATABASE_URL": database}):
            store = PostgresAuditStore()
            store.initialize()
            try:
                for _ in range(3):
                    self.assertEqual(store.generation_eligibility(tester, operation, 2), 'eligible')
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(lambda _: store.reserve_generation(tester, operation, uuid4(), 2), range(4)))
                self.assertEqual(results.count("reserved"), 1)
                self.assertEqual(results.count("duplicate"), 3)
                self.assertEqual(store.generation_eligibility(tester, operation, 2), 'duplicate')
                self.assertEqual(store.generation_eligibility(tester, uuid4(), 2), 'eligible')
                self.assertEqual(PostgresAuditStore().reserve_generation(tester, operation, uuid4(), 2), "duplicate")
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(lambda _: store.reserve_generation(tester, uuid4(), uuid4(), 2), range(4)))
                self.assertEqual(results.count("reserved"), 1)
                self.assertEqual(results.count("budget"), 3)
                self.assertEqual(store.generation_eligibility(tester, uuid4(), 2), 'budget')
            finally:
                with psycopg.connect(database) as connection:
                    connection.execute("DELETE FROM gateway_audit.generation_attempts WHERE tester_id = %s", (tester,))
