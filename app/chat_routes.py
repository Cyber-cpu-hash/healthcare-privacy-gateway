"""Protected text chat; only server-built masked history reaches OpenAI."""
import os
from uuid import UUID

from fastapi import APIRouter, Request, Security
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.audit import PostgresAuditStore, AuditUnavailable
from app.audit_route import AuditedRoute, record_decision
from app.auth import api_key_header
from app.bedrock import GenerationError, MAX_OUTPUT_TOKENS
from app.chat_masking import assemble, mask_messages, RESERVED_TOKEN
from app.chat_store import MAX_TURNS, MAX_TOTAL_BUDGET
from app.chat_grounding import verify_answer
from app.chat_review import snapshot as review_snapshot, display as review_display
from app.cloud_guard import reference_check as cloud_guard
from app.generation import settings_from_environment
from app.masking import restore_phi
from app.models import ClinicalRequest
from app.openai_provider import OpenAISettings, chat_payload, generate_chat
from app.phi_detector import detect_phi
from app.policy_engine import decide, contains_ssn, retain_chat_labels
from app.text_security import validate_note_characters
from app.pdf_extract import extract_pdf
from app.input_guard import suspicious_instructions
from app.local_review_budget import reserve_for_request
from starlette.concurrency import run_in_threadpool

router = APIRouter(route_class=AuditedRoute, dependencies=[Security(api_key_header)])


class EmptyRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')


class ChatReference(EmptyRequest):
    conversation_id: UUID = Field(strict=False)


class ChatTurn(ClinicalRequest):
    conversation_id: UUID = Field(strict=False)
    operation_id: UUID = Field(strict=False)
    version: int = Field(ge=0, le=MAX_TURNS)

    @field_validator('text')
    @classmethod
    def no_reserved_tokens(cls, text):
        if RESERVED_TOKEN.search(text):
            raise ValueError('Reserved token syntax')
        return text


def enabled(request):
    if os.environ.get('CHAT_ENABLED', 'false') != 'true':
        raise GenerationError('CHAT_DISABLED', 503)
    if os.environ.get('PHI_DETECTOR') != 'local_llm':
        raise GenerationError('PHI_DETECTION_UNAVAILABLE', 503)
    if not isinstance(request.app.state.audit_store, PostgresAuditStore):
        raise GenerationError('GENERATION_REQUIRES_POSTGRES', 503)


def restored_messages(messages, mapping):
    results = []
    for item in messages:
        # This history was created server-side, never supplied by the client.
        restored, unknown = restore_phi(item['content'], mapping)
        if unknown and item['role'] == 'assistant':
            raise GenerationError('CHAT_CONTEXT_INVALID', 503)
        results.append({'role': item['role'], 'content': restored})
    return results


def require_eligible(store, owner, operation, limit):
    try:
        eligibility = store.generation_eligibility(owner, operation, limit)
    except AuditUnavailable:
        raise GenerationError('GENERATION_AUDIT_UNAVAILABLE', 503) from None
    if eligibility == 'duplicate':
        raise GenerationError('GENERATION_ALREADY_ATTEMPTED', 409)
    if eligibility == 'budget':
        raise GenerationError('GENERATION_DAILY_LIMIT', 429)
    if eligibility != 'eligible':
        raise GenerationError('GENERATION_AUDIT_UNAVAILABLE', 503)


@router.post('/chat/open')
def open_chat(body: EmptyRequest, request: Request):
    enabled(request)
    session = request.app.state.chat_store.open(request.state.audit_tester_id)
    return request.app.state.chat_store.describe(session)


@router.post('/chat/state')
def chat_state(body: ChatReference, request: Request):
    enabled(request)
    store = request.app.state.chat_store
    session = store.acquire(request.state.audit_tester_id, body.conversation_id)
    try:
        # Reads do not extend retention; only user turns count as chat activity.
        messages = restored_messages(session.messages, session.mapping)
        users = [item['content'] for item in messages if item['role'] == 'user']
        return {**store.describe(session), 'messages': messages,
                'reviews': [review_display(review, original)
                            for review, original in zip(session.reviews, users)]}
    finally:
        session.lock.release()


@router.post('/chat/close')
def close_chat(body: ChatReference, request: Request):
    enabled(request)
    request.app.state.chat_store.close(request.state.audit_tester_id, body.conversation_id)
    return {'status': 'closed'}


@router.post('/chat/pdf-text')
async def pdf_text(request: Request):
    """Authenticated raw bytes, never multipart/UploadFile or a filesystem path."""
    enabled(request)
    if os.environ.get('PDF_UPLOAD_ENABLED') != 'true':
        raise GenerationError('PDF_UNAVAILABLE', 503)
    ids = request.headers.getlist('X-Conversation-ID')
    try:
        if len(ids) != 1 or request.query_params:
            raise ValueError()
        conversation_id = UUID(ids[0])
    except ValueError:
        raise GenerationError('PDF_INVALID_REQUEST', 422) from None
    chats = request.app.state.chat_store
    session = chats.acquire(request.state.audit_tester_id, conversation_id)
    deferred = False
    try:
        if session.pdf_used:
            raise GenerationError('PDF_ALREADY_ADDED', 409)
        request.app.state.pdf_limiter.admit(request.state.audit_tester_id)
        data = await request.body()  # Middleware already authenticated and bounded it.
        media_type = request.headers['content-type'].split(';', 1)[0].strip().lower()
        result = await run_in_threadpool(extract_pdf, data, lambda: reserve_for_request(request), media_type)
        del data
        if session.expired(chats.clock()):
            raise GenerationError('CHAT_NOT_FOUND', 404)
        kind = 'pdf' if media_type == 'application/pdf' else 'docx'
        request.state.model_metadata = {kind: {'pages': result['pages'],
            'characters': len(result['text']), 'status': 'extracted'}}
        # Consume the single-document slot only after the audit write succeeds.
        def finalize(success):
            try:
                if success and not session.expired(chats.clock()):
                    session.pdf_used = True
                elif session.expired(chats.clock()):
                    session.clear()
            finally:
                session.lock.release()
        request.state.chat_finalize = finalize
        deferred = True
        return {**chats.describe(session), **result, 'pdf_used': True,
                'status': 'extracted', 'privacy_checked': False}
    finally:
        if not deferred:
            session.lock.release()


@router.post('/chat/turn')
def chat_turn(body: ChatTurn, request: Request):
    from app.main import detect_for_request
    enabled(request)
    settings = settings_from_environment()
    if not isinstance(settings, OpenAISettings):
        raise GenerationError('CHAT_PROVIDER_UNSUPPORTED', 503)
    chats, audit = request.app.state.chat_store, request.app.state.audit_store
    owner = request.state.audit_tester_id
    session = chats.acquire(owner, body.conversation_id)
    request.state.chat_metadata = {'conversation_id': session.id, 'turn': session.version + 1}
    deferred, mapping = False, {}
    try:
        require_eligible(audit, owner, body.operation_id, settings.daily_requests)
        if body.version != session.version:
            raise GenerationError('CHAT_VERSION_CONFLICT', 409)
        if session.version >= MAX_TURNS:
            raise GenerationError('CHAT_TURN_LIMIT', 422)
        if session.spent_budget >= MAX_TOTAL_BUDGET:
            raise GenerationError('CHAT_BUDGET_LIMIT', 429)
        originals = restored_messages(session.messages, session.mapping)
        originals.append({'role': 'user', 'content': body.text})
        context, _ = assemble(originals)
        if suspicious_instructions(context):
            request.state.audit_action = 'BLOCK'
            raise GenerationError('PROMPT_INJECTION_BLOCKED', 422)
        # Keep the independent SSN invariant, including values split across turns.
        # Topic classification/routing is otherwise performed by the local LLM.
        user_context = '\n\n'.join(item['content'] for item in originals if item['role'] == 'user')
        if contains_ssn(context) or contains_ssn(user_context):
            decision = decide(user_context, [], 'chat', 'openai', {
                'confidentiality': 'V', 'sensitivity': [], 'action': 'BLOCK', 'uncertain': False})
            decision.authority = 'system'
            decision.model_action = None
            if decision.security_labels:
                decision.matched_rule_ids = ['SYSTEM_BLOCK_SSN']
                for label in decision.security_labels['meta']['security']:
                    label['extension'][1]['valueReference']['identifier']['value'] = 'gateway-ssn-invariant'
            record_decision(request, [], 'BLOCK', decision)
            return {**chats.describe(session), 'status': 'blocked', 'policy': decision.model_dump(),
                    'privacy_review': review_display(review_snapshot(originals, None, decision), body.text)}
        if len(context.encode()) > 40000:
            raise GenerationError('CHAT_CONTEXT_LIMIT', 422)
        findings, comparison = detect_for_request(context, request)
        messages, mapping, spans = mask_messages(originals, findings, session.mapping)
        masked_context, _ = assemble(messages)
        decision = decide(context, spans, 'chat', 'openai', comparison['local_llm'].get('assessment'))
        decision = retain_chat_labels(decision, session.reviews)
        record_decision(request, spans, decision.action, decision)
        if decision.action == 'BLOCK':
            return {**chats.describe(session), 'status': 'blocked', 'policy': decision.model_dump(),
                    'privacy_review': review_display(review_snapshot(
                        originals, comparison, decision, messages[-1]['content']), body.text)}
        guard = cloud_guard(spans, comparison['presidio']['entities'], masked_context, mapping, detect_phi)
        if comparison['presidio']['status'] != 'complete':
            guard['status'] = 'unavailable'
        request.state.phi_detection['cloud_guard'] = guard
        _, budget = chat_payload(messages, settings.model_id)
        reservation_budget = budget + MAX_OUTPUT_TOKENS
        if session.spent_budget + reservation_budget > MAX_TOTAL_BUDGET:
            raise GenerationError('CHAT_BUDGET_LIMIT', 429)
        if session.expired(chats.clock()):
            raise GenerationError('CHAT_NOT_FOUND', 404)
        try:
            reservation = audit.reserve_generation(owner, body.operation_id, request.state.audit_request_id, settings.daily_requests)
        except AuditUnavailable:
            raise GenerationError('GENERATION_AUDIT_UNAVAILABLE', 503) from None
        if reservation != 'reserved':
            code, status = {'duplicate': ('GENERATION_ALREADY_ATTEMPTED', 409),
                            'budget': ('GENERATION_DAILY_LIMIT', 429)}.get(reservation, ('GENERATION_AUDIT_UNAVAILABLE', 503))
            raise GenerationError(code, status)
        # Ambiguous provider failures consume the conservative budget and the
        # durable per-tester allowance. No automatic retry or history append.
        session.spent_budget += reservation_budget
        request.state.model_metadata = {'model_id': settings.model_id}
        result = generate_chat(messages, settings)
        request.state.model_metadata = result['metadata']
        if 'error' in result:
            raise GenerationError(result['error'], 502)
        reply, grounding = verify_answer(result['text'], messages)
        request.state.model_metadata = {**result['metadata'], 'grounding': grounding}
        try:
            validate_note_characters(reply)
            if any(value in reply for value in mapping.values()):
                raise ValueError('Unmasked known identifier')
            output_guard = cloud_guard([], [], reply, mapping, detect_phi)
            request.state.phi_detection['output_reference'] = output_guard
            # verify_answer already restricts output to complete exact excerpts
            # of approved masked user turns. Presidio cannot reject those excerpts.
            if contains_ssn(reply):
                raise ValueError('Unsafe assistant output')
        except Exception:
            request.state.audit_action = 'BLOCK'
            raise GenerationError('CHAT_RESPONSE_BLOCKED', 502) from None
        restored, unknown = restore_phi(reply, mapping)
        if unknown:
            raise GenerationError('MODEL_UNKNOWN_PLACEHOLDERS', 502)
        new_messages = messages + [{'role': 'assistant', 'content': reply}]
        chat_payload(new_messages, settings.model_id)  # Bound retained history too.
        if session.expired(chats.clock()):
            raise GenerationError('CHAT_NOT_FOUND', 404)
        review = review_snapshot(originals, comparison, decision,
                                 messages[-1]['content'], guard, reply, grounding)
        # Publish conversation state only after the final audit write succeeds.
        # Keep the per-conversation lock held until AuditedRoute finalizes it.
        def finalize(success):
            try:
                if success and not session.expired(chats.clock()):
                    session.messages = new_messages
                    session.reviews.append(review)
                    session.mapping = dict(mapping)
                    session.version += 1
                    session.touched = chats.clock()
                elif session.expired(chats.clock()):
                    session.clear()
            finally:
                mapping.clear()
                session.lock.release()
        request.state.chat_finalize = finalize
        deferred = True
        return {**chats.describe(session), 'version': session.version + 1,
                'turns_remaining': MAX_TURNS - session.version - 1,
                'idle_seconds_remaining': 900, 'status': 'complete',
                'reply': restored, 'masked_user_message': messages[-1]['content'],
                'policy': decision.model_dump(), 'guard': guard, 'grounding': grounding,
                'privacy_review': review_display(review, body.text)}
    finally:
        if not deferred:
            mapping.clear()
            if session.expired(chats.clock()):
                session.clear()
            session.lock.release()
