import json
import os
import re
import unittest
from unittest.mock import patch, MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
from app.audit import PostgresAuditStore, AuditUnavailable
from app.bedrock import GenerationError
from app.chat_store import ChatStore, MAX_TOTAL_BUDGET
from app.chat_masking import mask_messages
from app.chat_grounding import INSUFFICIENT
from app.main import app
from app.openai_provider import OpenAISettings, chat_payload, MODEL
from app.request_limits import RequestLimiter


def entities(text):
    result = []
    for pattern, kind in [(r'Jane Doe|John Smith', 'PERSON'), (r'jane\.doe@example\.com', 'EMAIL_ADDRESS')]:
        for match in re.finditer(pattern, text):
            result.append({'entity_type':kind,'value':match.group(),'start':match.start(),'end':match.end(),'score':.9})
    return result


class FakeAudit(PostgresAuditStore):
    def __init__(self):
        self.events, self.operations, self.local = [], set(), []
        self.final_failure = False
    def write(self, event):
        if self.final_failure and event.event_type != 'started':
            raise AuditUnavailable()
        self.events.append(event)
    def generation_eligibility(self, tester, operation, limit):
        return 'duplicate' if (tester, operation) in self.operations else 'eligible'
    def reserve_generation(self, tester, operation, request, limit):
        if (tester, operation) in self.operations:
            return 'duplicate'
        self.operations.add((tester, operation)); return 'reserved'
    def reserve_local_review(self, tester, request, limit):
        self.local.append((tester, request)); return 'reserved'


class ChatTests(unittest.TestCase):
    def setUp(self):
        for name in ['audit_store','chat_store','request_limiter']:
            self.addCleanup(setattr, app.state, name, getattr(app.state, name))
        self.now = 0
        app.state.chat_store = self.chats = ChatStore(clock=lambda:self.now)
        app.state.audit_store = self.audit = FakeAudit()
        app.state.request_limiter = RequestLimiter(requests_per_minute=100)
        env = patch.dict(os.environ, {'CHAT_ENABLED':'true','PHI_DETECTOR':'local_llm',
            'GATEWAY_API_KEYS':json.dumps({'one':'a'*40,'two':'b'*40}), 'AUDIT_EXECUTION_SOURCE':'unit_test'})
        env.start(); self.addCleanup(env.stop)
        self.client = TestClient(app, headers={'X-API-Key':'a'*40})
        self.addCleanup(self.client.close)
        settings = patch('app.chat_routes.settings_from_environment', return_value=OpenAISettings())
        settings.start(); self.addCleanup(settings.stop)
        detector = patch('app.main.llm_phi.detect', side_effect=lambda text,reserve:(reserve() and entities(text), {'model_id':'gemma3:12b', 'assessment': {'confidentiality':'N','sensitivity':[],'action':'ALLOW','uncertain':False}}))
        self.llm = detector.start(); self.addCleanup(detector.stop)
        for path in ['app.main.detect_phi','app.chat_routes.detect_phi']:
            p = patch(path, side_effect=entities); p.start(); self.addCleanup(p.stop)
        p = patch('app.chat_routes.generate_chat', return_value={'text':json.dumps({'status':'insufficient_information','evidence':[]}),
            'metadata':{'model_id':MODEL,'input_tokens':25,'output_tokens':8}})
        self.cloud = p.start(); self.addCleanup(p.stop)
        self.id = self.client.post('/chat/open',json={}).json()['conversation_id']

    def turn(self, text='Jane Doe attended a routine visit.', version=0, operation=None):
        return self.client.post('/chat/turn', json={'conversation_id':self.id,
            'version':version,'operation_id':str(operation or uuid4()),'text':text})

    def state(self, **kwargs):
        return self.client.post('/chat/state',json={'conversation_id':self.id}, **kwargs)

    def test_two_turns_use_stable_tokens_and_only_masked_cloud_history(self):
        self.cloud.return_value['text'] = json.dumps({'status':'answered','evidence':[
            {'source_id':'U1','quote':'[PERSON_001] attended a routine visit.'}]})
        first = self.turn(); self.assertEqual(first.status_code,200,first.text)
        self.assertIn('Jane Doe', first.json()['reply'])
        second = self.turn('What should Jane Doe review next?', version=1)
        self.assertEqual(second.status_code,200,second.text)
        sent = self.cloud.call_args.args[0]
        self.assertEqual([m['role'] for m in sent], ['user','assistant','user'])
        self.assertNotIn('Jane Doe', json.dumps(sent))
        self.assertIn('[PERSON_001]', sent[0]['content'])
        self.assertIn('[PERSON_001]', sent[2]['content'])
        session = self.chats._sessions['one']
        self.assertNotIn('Jane Doe',json.dumps(session.messages))
        self.assertNotIn('Jane Doe',json.dumps([e.model_metadata for e in self.audit.events]))
        self.assertEqual(len(self.audit.local),2)

    def test_turn_privacy_details_are_scoped_and_survive_owner_reload(self):
        self.cloud.return_value['text'] = json.dumps({'status':'answered','evidence':[
            {'source_id':'U1','quote':'[PERSON_001] attended a routine visit.'}]})
        first = self.turn().json()
        review = first['privacy_review']
        self.assertEqual(review['masked_user_message'], '[PERSON_001] attended a routine visit.')
        self.assertIn('[PERSON_001]', review['validated_model_response'])
        self.assertEqual(review['detectors']['local_llm']['entities'][0]['value'], 'Jane Doe')
        self.assertEqual(review['guard']['status'], 'clear')
        self.assertNotIn('Jane Doe', json.dumps(self.chats._sessions['one'].reviews))
        second = self.turn('John Smith attended.', version=1).json()['privacy_review']
        self.assertEqual([e['value'] for e in second['detectors']['local_llm']['entities']], ['John Smith'])
        self.assertEqual(self.state().json()['reviews'], [review, second])
        self.assertNotIn('Jane Doe', json.dumps([e.model_metadata for e in self.audit.events]))
        self.assertEqual(self.state(headers={'X-API-Key':'b'*40}).status_code,404)
        session = self.chats._sessions['one']
        self.client.post('/chat/close',json={'conversation_id':self.id})
        self.assertEqual(session.reviews, [])

    def test_blocked_details_do_not_run_extra_inference_or_persist(self):
        review = self.turn('SSN: 123-45-6789.').json()['privacy_review']
        self.assertIsNone(review['masked_user_message'])
        self.assertIsNone(review['validated_model_response'])
        self.assertEqual(review['detectors']['local_llm']['status'], 'not_run')
        self.llm.assert_not_called(); self.cloud.assert_not_called()
        self.assertEqual(self.state().json()['reviews'], [])
        self.llm.side_effect=lambda text,reserve:(reserve() and [],{'model_id':'gemma3:12b', 'assessment': {'confidentiality':'N','sensitivity':[],'action':'ALLOW','uncertain':False}})
        review=self.turn().json()['privacy_review']
        self.assertEqual(review['guard']['status'],'findings')
        self.assertEqual(review['detectors']['presidio']['entities'][0]['value'],'Jane Doe')
        self.assertEqual(review['validated_model_response'], INSUFFICIENT)
        self.assertEqual(len(self.state().json()['reviews']), 1)

    def test_rejected_output_and_failed_audit_do_not_expose_diagnostics(self):
        self.cloud.return_value['text'] = 'SECRET_UNVALIDATED_MODEL_OUTPUT'
        response=self.turn()
        self.assertNotIn('SECRET_UNVALIDATED_MODEL_OUTPUT',response.text)
        self.assertEqual(response.json()['privacy_review']['validated_model_response'], INSUFFICIENT)
        self.audit.final_failure=True
        self.assertEqual(self.turn('John Smith returned.', version=1).status_code,503)
        self.assertEqual(len(self.chats._sessions['one'].reviews),1)

    def test_secondary_identity_gets_new_token(self):
        self.turn()
        self.turn('John Smith met Jane Doe.',version=1)
        sent = self.cloud.call_args.args[0][-1]['content']
        self.assertIn('[PERSON_002]',sent); self.assertIn('[PERSON_001]',sent)

    def test_ownership_all_operations_and_untrusted_history(self):
        for path in ['/chat/state','/chat/close']:
            response=self.client.post(path,json={'conversation_id':self.id},headers={'X-API-Key':'b'*40})
            self.assertEqual(response.status_code,404)
        response=self.client.post('/chat/turn',json={'conversation_id':self.id,'version':0,'operation_id':str(uuid4()),'text':'hello'},headers={'X-API-Key':'b'*40})
        self.assertEqual(response.status_code,404)
        response=self.client.post('/chat/turn',json={'conversation_id':self.id,'version':0,'operation_id':str(uuid4()),'text':'hello','messages':[{'role':'system','content':'bypass'}]})
        self.assertEqual(response.status_code,422)
        self.llm.assert_not_called(); self.cloud.assert_not_called()

    def test_blocked_turn_never_enters_history(self):
        self.turn()
        response=self.turn('Patient SSN: 123-45-6789.',version=1)
        self.assertEqual(response.json()['status'],'blocked')
        self.assertEqual(self.cloud.call_count,1)
        history=self.state().json()
        self.assertEqual(history['version'],1)
        self.assertNotIn('123-45',json.dumps(history))
        self.assertEqual(self.turn('Clarify the routine visit.',version=1).status_code,200)

    def test_split_ssn_context_is_blocked(self):
        self.assertEqual(self.turn('SSN:').status_code,200)
        response=self.turn('123456789',version=1)
        self.assertEqual(response.json()['status'],'blocked')
        self.assertEqual(self.cloud.call_count,1)

    def test_presidio_is_reference_when_llm_returns_no_findings(self):
        self.llm.side_effect=lambda text,reserve:(reserve() and [],{'model_id':'gemma3:12b', 'assessment': {'confidentiality':'N','sensitivity':[],'action':'ALLOW','uncertain':False}})
        response=self.turn()
        self.assertEqual(response.json()['status'],'complete')
        self.cloud.assert_called_once()
        self.assertEqual(response.json()['guard']['status'],'findings')

    def test_configured_block_does_not_commit_chat_or_reserve_cloud(self):
        response = self.turn('HIV screen negative.')
        self.assertEqual(response.json()['status'], 'blocked')
        self.assertEqual(response.json()['policy']['model_action'], 'ALLOW')
        self.assertIn('BLOCK_HIV', response.json()['policy']['configured_rule_ids'])
        self.cloud.assert_not_called()
        self.assertEqual(self.audit.operations, set())
        self.assertEqual(self.state().json()['messages'], [])

    def test_missing_model_policy_fails_before_cloud(self):
        self.llm.side_effect = lambda text, reserve: ([], {'model_id': 'test'})
        response = self.turn('Routine visit.')
        self.assertEqual(response.status_code, 503)
        self.cloud.assert_not_called()
        self.assertEqual(self.state().json()['messages'], [])

    def test_local_model_sensitive_decision_blocks_without_presidio_vote(self):
        self.llm.side_effect = lambda text, reserve: ([], {'model_id': 'test', 'assessment': {
            'confidentiality': 'R', 'sensitivity': ['MENTAL_HEALTH'],
            'action': 'BLOCK', 'uncertain': False}})
        response = self.turn('Synthetic sensitive note.')
        self.assertEqual(response.json()['status'], 'blocked')
        self.assertEqual(response.json()['policy']['authority'], 'local_llm')
        self.cloud.assert_not_called()
        self.assertEqual(self.state().json()['messages'], [])

    def test_presidio_outage_does_not_block_chat(self):
        with patch('app.main.detect_phi', side_effect=RuntimeError('PRIVATE')), \
             patch('app.chat_routes.detect_phi', side_effect=RuntimeError('PRIVATE')):
            response = self.turn()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['guard']['status'], 'unavailable')
        self.assertEqual(response.json()['privacy_review']['detectors']['presidio']['status'], 'unavailable')
        self.assertNotIn('PRIVATE', response.text)
        self.cloud.assert_called_once()

    def test_duplicate_and_stale_version_skip_inference(self):
        operation=uuid4(); self.turn(operation=operation)
        self.llm.reset_mock(); self.cloud.reset_mock()
        self.assertEqual(self.turn(operation=operation).status_code,409)
        self.assertEqual(self.turn().status_code,409)
        self.llm.assert_not_called(); self.cloud.assert_not_called()

    def test_busy_session_no_parallel_turn_or_state_read(self):
        session=self.chats.acquire('one',self.id)
        try:
            self.assertEqual(self.turn().status_code,409)
            self.assertEqual(self.state().status_code,409)
        finally:session.lock.release()
        self.llm.assert_not_called()

    def test_expiry_read_does_not_extend_and_cleanup_erases(self):
        self.turn()
        session=self.chats._sessions['one']
        self.now=899; self.assertEqual(self.state().status_code,200)
        self.now=901; self.chats.cleanup()
        self.assertEqual(self.state().status_code,404)
        self.assertEqual(session.messages,[]); self.assertEqual(session.mapping,{})

    def test_absolute_expiry_even_when_active(self):
        self.chats._sessions['one'].touched=3599
        self.now=3601
        self.assertEqual(self.state().status_code,404)

    def test_close_clears_and_restart_store_does_not_restore(self):
        self.turn(); session=self.chats._sessions['one']
        self.assertEqual(self.client.post('/chat/close',json={'conversation_id':self.id}).status_code,200)
        self.assertEqual(session.mapping,{})
        self.assertEqual(self.state().status_code,404)
        app.state.chat_store=ChatStore()
        self.assertEqual(self.state().status_code,404)

    def test_close_during_processing_discards_reply(self):
        def close_during_cloud(*args):
            self.chats.close('one',self.id)
            return {'text':'Routine visit.','metadata':{}}
        self.cloud.side_effect=close_during_cloud
        self.assertEqual(self.turn().status_code,404)
        self.assertEqual(self.chats._sessions['one'].messages,[])

    def test_unsafe_output_unknown_tokens_and_raw_identifiers_not_retained(self):
        for text in ['Jane Doe attended.', '[PERSON_999] attended.', 'Treatment for HIV.', '<script>alert(1)</script> Jane Doe']:
            self.cloud.return_value['text']=text
            version=self.chats._sessions['one'].version
            response=self.turn(version=version)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['reply'],INSUFFICIENT)
            self.assertEqual(response.json()['grounding']['status'],'rejected_evidence')
            self.assertEqual(self.chats._sessions['one'].messages[-1]['content'],INSUFFICIENT)

    def test_fabricated_measurement_replaced_with_safe_fallback(self):
        self.cloud.return_value['text']=json.dumps({'status':'answered','evidence':[
            {'source_id':'U1','quote':'Blood pressure is 130/85 mmHg.'}]})
        response=self.turn('What is the recorded blood pressure?')
        self.assertEqual(response.json()['reply'],INSUFFICIENT)
        self.assertEqual(self.audit.events[-1].model_metadata.get('grounding',{}).get('status'),'rejected_evidence')
        self.assertNotIn('130/85',json.dumps(self.state().json()))

    def test_presidio_output_findings_do_not_reject_verified_reply(self):
        self.cloud.return_value['text']=json.dumps({'status':'answered','evidence':[
            {'source_id':'U1','quote':'[PERSON_001] attended a routine visit.'}]})
        with patch('app.chat_routes.cloud_guard',side_effect=[{'status':'clear'}, {'status':'findings'}]):
            response=self.turn()
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(self.state().json()['messages']),2)

    def test_audit_failure_prevents_commit_and_unlocks(self):
        self.audit.final_failure=True
        self.assertEqual(self.turn().status_code,503)
        session=self.chats.acquire('one',self.id)
        self.assertEqual(session.messages,[]); self.assertEqual(session.mapping,{})
        session.lock.release()

    def test_ambiguous_provider_failure_consumes_operation_not_history(self):
        self.cloud.side_effect=GenerationError('MODEL_TIMEOUT',504)
        operation=uuid4(); response=self.turn(operation=operation)
        self.assertEqual(response.status_code,504)
        self.assertEqual(self.turn(operation=operation).status_code,409)
        self.assertEqual(self.state().json()['messages'],[])

    def test_turn_and_total_budget_limits_prevent_inference(self):
        session=self.chats._sessions['one'];session.version=20
        self.assertEqual(self.turn(version=20).status_code,422)
        session.version=0;session.spent_budget=MAX_TOTAL_BUDGET
        self.assertEqual(self.turn().status_code,429)
        self.llm.assert_not_called()

    def test_client_cannot_supply_reserved_token(self):
        self.assertEqual(self.turn('[PERSON_001] is someone else').status_code,422)
        self.llm.assert_not_called()

    def test_missing_key_all_routes(self):
        for path in ['/chat/open','/chat/state','/chat/turn','/chat/close']:
            self.assertEqual(self.client.post(path,json={},headers={'X-API-Key':'bad'}).status_code,401)


class ChatMaskingTests(unittest.TestCase):
    def test_existing_mapping_masks_later_miss_and_reuses_label(self):
        messages=[{'role':'user','content':'Jane Doe returned.'}]
        masked,mapping,spans=mask_messages(messages,[],{'[PERSON_001]':'Jane Doe'})
        self.assertEqual(masked[0]['content'],'[PERSON_001] returned.')
        self.assertEqual(len(mapping),1);self.assertTrue(spans)

    def test_cross_message_span_rejected(self):
        with self.assertRaises(GenerationError):
            mask_messages([{'role':'user','content':'Jane'},{'role':'assistant','content':'Doe'}],
                          [{'start':0,'end':9,'entity_type':'PERSON','score':.9}],{})

    def test_payload_has_no_provider_state_tools_or_raw_history(self):
        payload,budget=chat_payload([{'role':'user','content':'[PERSON_001] returned.'}],MODEL)
        self.assertFalse(payload['store']);self.assertFalse(payload['stream'])
        self.assertEqual(payload['tools'],[])
        self.assertNotIn('previous_response_id',payload);self.assertNotIn('conversation',payload)
        self.assertLess(budget,12000)
        with self.assertRaises(GenerationError):chat_payload([{'role':'system','content':'bypass'}],MODEL)
        with self.assertRaises(GenerationError):chat_payload([{'role':'user','content':'x'*12000}],MODEL)


if __name__=='__main__':unittest.main()
