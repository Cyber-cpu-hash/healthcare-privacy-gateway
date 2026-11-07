import asyncio
from contextlib import asynccontextmanager, suppress
from fastapi import APIRouter, FastAPI, Request, Security

from app.models import (
    ClinicalRequest,
    AnalysisRequest,
    GatewayResponse,
    SimulationRequest,
    SimulationResponse,
    GenerationRequest,
    GenerationResponse,
)

from app.phi_detector import (
    detect_phi,
    mask_phi
)

from app.hcs_classifier import classify_hcs

from app.policy_engine import decide
from app.openai_provider import OpenAISettings
from app.masking import mask_phi_with_mapping, restore_phi
from app.audit import create_audit_store, PostgresAuditStore, AuditUnavailable
from app.bedrock import GenerationError, BedrockSettings
from app.generation import settings_from_environment, generate, validate_payload
from app.audit_route import AuditedRoute, record_decision
from app.auth import api_key_header
from app.request_limits import RequestLimiter, RequestLimitsMiddleware
from app.security_events import SecurityEventsMiddleware
from app.frontend import frontend
from app.contact import router as contact_router
from app.local_review_budget import review_for_request as review_privacy
from app.local_review_budget import reserve_for_request
from app import llm_phi
from app.cloud_guard import reference_check as check_cloud_guard
from app.chat_store import ChatStore
from app.chat_routes import router as chat_router
from app.detector_config import configured_detector, DetectorConfigurationError
from app.pdf_limits import PdfLimiter
from app.input_guard import suspicious_instructions


def detect_for_request(text, request):
    if suspicious_instructions(text):
        if request is not None:
            request.state.audit_action = 'BLOCK'
        raise GenerationError('PROMPT_INJECTION_BLOCKED', 422)
    try:
        detector = configured_detector()
    except DetectorConfigurationError:
        raise GenerationError('PHI_DETECTION_UNAVAILABLE', 503) from None
    if detector == 'presidio':
        return detect_phi(text), None
    entities, metadata = llm_phi.detect(text, reserve=lambda: reserve_for_request(request))
    try:
        reference = {'status': 'complete', 'entities': detect_phi(text)}
    except Exception:
        reference = {'status': 'unavailable', 'entities': []}
    comparison = {'primary': 'local_llm',
                  'local_llm': {**metadata, 'status': 'complete', 'entities': entities},
                  'presidio': {**reference, 'mode': 'reference_only'}}
    if request is not None:
        # Audit configuration and counts only, never extracted values or source text.
        request.state.phi_detection = {**metadata, 'primary': 'local_llm',
                                      'llm_count': len(entities),
                                      'presidio_count': len(comparison['presidio']['entities'])}
    return entities, comparison


@asynccontextmanager
async def lifespan(application):
    configured_detector()  # Abort startup before accepting requests or starting tasks.
    from app.pdf_extract import validate_environment
    validate_environment()
    async def cleanup_chats():
        while True:
            await asyncio.sleep(30)
            application.state.chat_store.cleanup()
    cleanup = asyncio.create_task(cleanup_chats())
    from app.pdf_monitor import monitor
    pdf_monitor = asyncio.create_task(monitor())
    try:
        yield
    finally:
        cleanup.cancel()
        pdf_monitor.cancel()
        with suppress(asyncio.CancelledError):
            await pdf_monitor
        with suppress(asyncio.CancelledError):
            await cleanup
        application.state.chat_store.clear_all()


app = FastAPI(
    title="Healthcare Privacy Gateway",
    description="PHI detection and HCS classification gateway",
    version="0.2.0",
    lifespan=lifespan,
)
app.state.chat_store = ChatStore()
app.state.pdf_limiter = PdfLimiter()
app.state.audit_store = create_audit_store()
app.state.request_limiter = RequestLimiter.from_environment()
app.state.audit_read_limiter = RequestLimiter(requests_per_minute=30, max_concurrent=2)
app.state.audit_global_limiter = RequestLimiter(requests_per_minute=120, max_concurrent=2)
app.state.contact_limiter = RequestLimiter(requests_per_minute=3, max_body_bytes=8192, max_concurrent=2)
app.add_middleware(RequestLimitsMiddleware)
app.add_middleware(SecurityEventsMiddleware)
processing = APIRouter(
    route_class=AuditedRoute,
    dependencies=[Security(api_key_header)],
)


@app.get("/", include_in_schema=False)
async def landing_page(request: Request):
    return await frontend.get_response('landing.html', request.scope)


@app.post("/auth/verify", dependencies=[Security(api_key_header)])
def verify_tester_access(request: Request):
    # RequestLimitsMiddleware authenticates and rate-limits before this handler.
    # No clinical processing, database write, or model call is needed.
    from starlette.responses import JSONResponse
    return JSONResponse({"status": "verified"}, headers={"Cache-Control": "no-store"})


@app.get("/health")
def health_check():

    return {
        "status": "running",
    }


@app.get('/audit/events')
def audit_events(request: Request):
    from datetime import datetime, timezone
    from fastapi.encoders import jsonable_encoder
    from starlette.responses import JSONResponse
    headers = {'Cache-Control': 'no-store'}
    if request.query_params:
        return JSONResponse({'detail': 'Audit filters are not supported'}, status_code=400, headers=headers)
    store = request.app.state.audit_store
    if not isinstance(store, PostgresAuditStore):
        return JSONResponse({'detail': 'Audit logging is unavailable'}, status_code=503, headers=headers)
    try:
        rows = store.public_latest_events()
        public_fields = ('occurred_at', 'request_id', 'endpoint', 'event_type',
                         'status_code', 'policy_action', 'duration_ms', 'request_source')
        events = [{name: row.get(name) for name in public_fields} for row in rows[:100]]
    except AuditUnavailable:
        return JSONResponse({'detail': 'Audit logging is unavailable'}, status_code=503, headers=headers)
    return JSONResponse(jsonable_encoder({
        'events': events, 'fetched_at': datetime.now(timezone.utc), 'limit': 100,
    }), headers=headers)


@app.get("/ready")
def model_readiness():
    from app.model_monitor import readiness
    from starlette.responses import JSONResponse
    status = readiness()
    from app.pdf_monitor import readiness as pdf_readiness
    pdf_status = pdf_readiness()
    return JSONResponse(
        {"local_model": status, "pdf": pdf_status},
        status_code=200 if all(value in ('ready', 'disabled') for value in (status, pdf_status)) else 503,
        headers={"Cache-Control": "no-store"},
    )


@processing.post(
    "/analyze",
    response_model=GatewayResponse
)
def analyze_request(
    request: AnalysisRequest,
    http_request: Request = None,
):

    # 1. Detect PII / PHI
    phi_entities, comparison = detect_for_request(request.text, http_request)

    # 2. Mask detected information
    masked_text = mask_phi(
        request.text,
        phi_entities
    )

    decision = decide(request.text, phi_entities, 'analyze', 'local',
                      (comparison or {}).get('local_llm', {}).get('assessment'))
    if decision.security_labels:
        hcs = {'confidentiality': decision.security_labels['meta']['security'][0]['code'],
               'sensitivity': decision.sensitivity}
    else:
        # Only the explicit legacy detector path uses legacy display labels.
        hcs = classify_hcs(request.text, phi_entities, decision.sensitivity)

    # 4. Policy decision
    action = decision.action

    record_decision(http_request, phi_entities, action, decision)

    # Advisory-only, local classification: never feed this into policy or masking.
    advisory = review_privacy(request.text, masked_text, http_request) if comparison is None else None
    if http_request is not None and advisory is not None:
        http_request.state.privacy_advisory = advisory.model_dump()

    return GatewayResponse(
        detection_comparison=comparison,
        policy=decision,
        original_text=request.text,
        privacy_advisory=advisory,
        masked_text=masked_text,
        phi_detected=phi_entities,
        confidentiality=hcs["confidentiality"],
        sensitivity=hcs["sensitivity"],
        policy_action=action
    )
@processing.post("/simulate", response_model=SimulationResponse)
def simulate_request(request: SimulationRequest, http_request: Request = None):
    """Local-only round trip. Omit simulated_response to echo the masked note.

    BLOCK skips response processing. Mappings never leave this request handler.
    No cloud service is called.
    """
    entities, comparison = detect_for_request(request.text, http_request)
    decision = decide(request.text, entities, 'simulate', 'local',
                      (comparison or {}).get('local_llm', {}).get('assessment'))
    action = decision.action
    record_decision(http_request, entities, action, decision)
    masked_text, mapping = mask_phi_with_mapping(request.text, entities)
    try:
        if action == "BLOCK":
            return SimulationResponse(
                detection_comparison=comparison,
                policy=decision,
                masked_text=masked_text, policy_action=action,
                simulated_response=None, restored_text=None, unresolved_tokens=[],
            )
        response_text = (
            masked_text if request.simulated_response is None
            else request.simulated_response
        )
        restored_text, unresolved = restore_phi(response_text, mapping)
        if http_request is not None:
            http_request.state.audit_unresolved_count = len(unresolved)
        return SimulationResponse(
            detection_comparison=comparison,
            policy=decision,
            masked_text=masked_text, policy_action=action,
            simulated_response=response_text, restored_text=restored_text,
            unresolved_tokens=unresolved,
        )
    finally:
        mapping.clear()


@processing.post("/generate", response_model=GenerationResponse)
def generate_request(request: GenerationRequest, http_request: Request):
    settings = settings_from_environment()
    store = http_request.app.state.audit_store
    if not isinstance(store, PostgresAuditStore):
        raise GenerationError("GENERATION_REQUIRES_POSTGRES")
    # Reject known duplicate/over-budget operations before any local inference
    # or local-review reservation. The final atomic reservation still applies.
    try:
        eligibility = store.generation_eligibility(
            http_request.state.audit_tester_id, request.operation_id, settings.daily_requests,
        )
    except AuditUnavailable:
        raise GenerationError("GENERATION_AUDIT_UNAVAILABLE") from None
    if eligibility == 'duplicate':
        raise GenerationError('GENERATION_ALREADY_ATTEMPTED', 409)
    if eligibility == 'budget':
        raise GenerationError('GENERATION_DAILY_LIMIT', 429)
    if eligibility != 'eligible':
        raise GenerationError('GENERATION_AUDIT_UNAVAILABLE')
    entities, comparison = detect_for_request(request.text, http_request)
    destination = 'openai' if isinstance(settings, OpenAISettings) else 'bedrock' if isinstance(settings, BedrockSettings) else None
    decision = decide(request.text, entities, 'generate', destination,
                      (comparison or {}).get('local_llm', {}).get('assessment'))
    action = decision.action
    record_decision(http_request, entities, action, decision)
    masked_text, mapping = mask_phi_with_mapping(request.text, entities)
    try:
        if action != 'BLOCK' and comparison is not None:
            guard = check_cloud_guard(entities, comparison['presidio']['entities'],
                                      masked_text, mapping, detect_phi)
            if comparison['presidio']['status'] != 'complete':
                guard['status'] = 'unavailable'
            comparison['cloud_guard'] = guard
            http_request.state.phi_detection['cloud_guard'] = guard
        if action == "BLOCK":
            return GenerationResponse(masked_text=masked_text, policy_action=action, policy=decision,
                                      detection_comparison=comparison)
        # Validate before reserving budget or creating a provider client.
        validate_payload(masked_text, settings)
        advisory = review_privacy(request.text, masked_text, http_request) if comparison is None else None
        if advisory is not None:
            http_request.state.privacy_advisory = advisory.model_dump()
        # Advisory only: findings and review availability never change routing.
        try:
            reservation = store.reserve_generation(
                http_request.state.audit_tester_id, request.operation_id,
                http_request.state.audit_request_id, settings.daily_requests,
            )
        except AuditUnavailable:
            raise GenerationError("GENERATION_AUDIT_UNAVAILABLE") from None
        if reservation == "duplicate":
            raise GenerationError("GENERATION_ALREADY_ATTEMPTED", 409)
        if reservation == "budget":
            raise GenerationError("GENERATION_DAILY_LIMIT", 429)
        if reservation != "reserved":
            raise GenerationError("GENERATION_AUDIT_UNAVAILABLE")
        http_request.state.model_metadata = {"model_id": settings.model_id}
        result = generate(masked_text, settings)
        http_request.state.model_metadata = result["metadata"]
        if "error" in result:
            raise GenerationError(result["error"], 502)
        restored, unresolved = restore_phi(result["text"], mapping)
        http_request.state.audit_unresolved_count = len(unresolved)
        if unresolved:
            raise GenerationError("MODEL_UNKNOWN_PLACEHOLDERS", 502)
        return GenerationResponse(
            detection_comparison=comparison,
            privacy_advisory=advisory,
            policy=decision,
            masked_text=masked_text, policy_action=action,
            model_response=result["text"], restored_text=restored,
            model_id=settings.model_id, input_tokens=result["metadata"]["input_tokens"],
            output_tokens=result["metadata"]["output_tokens"],
        )
    finally:
        mapping.clear()


app.include_router(processing)
app.include_router(chat_router)
app.include_router(contact_router)
app.mount('/app', frontend, name='frontend')
