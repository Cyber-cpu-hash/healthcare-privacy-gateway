from fastapi import APIRouter, FastAPI, Request, Security

from app.models import (
    ClinicalRequest,
    GatewayResponse,
    SimulationRequest,
    SimulationResponse,
)

from app.phi_detector import (
    detect_phi,
    mask_phi
)

from app.hcs_classifier import classify_hcs

from app.policy_engine import evaluate_policy
from app.policy_llm import get_advice, stricter
from app.masking import mask_phi_with_mapping, restore_phi
from app.audit import create_audit_store
from app.audit_route import AuditedRoute, record_decision
from app.auth import api_key_header
from app.request_limits import RequestLimiter, RequestLimitsMiddleware
from app.security_events import SecurityEventsMiddleware
from app.frontend import frontend


app = FastAPI(
    title="Healthcare Privacy Gateway",
    description="PHI detection and HCS classification gateway",
    version="0.2.0"
)
app.state.audit_store = create_audit_store()
app.state.request_limiter = RequestLimiter.from_environment()
app.add_middleware(RequestLimitsMiddleware)
app.add_middleware(SecurityEventsMiddleware)
processing = APIRouter(
    route_class=AuditedRoute,
    dependencies=[Security(api_key_header)],
)


@app.get("/", include_in_schema=False)
async def landing_page(request: Request):
    return await frontend.get_response('landing.html', request.scope)


@app.get("/health")
def health_check():

    return {
        "status": "running",
    }


@processing.post(
    "/analyze",
    response_model=GatewayResponse
)
def analyze_request(
    request: ClinicalRequest,
    http_request: Request = None,
):

    # 1. Detect PII / PHI
    phi_entities = detect_phi(
        request.text
    )

    # 2. Mask detected information
    masked_text = mask_phi(
        request.text,
        phi_entities
    )

    # 3. HCS classification
    hcs = classify_hcs(
        request.text,
        phi_entities
    )

    # 4. Policy decision
    action = evaluate_policy(
        hcs["confidentiality"],
        hcs["sensitivity"]
    )

    # 5. Optional local Policy LLM (off unless POLICY_LLM_ENABLED=1).
    #    It can only make the action stricter; errors fail closed to BLOCK.
    advice = get_advice(request.text)
    action = stricter(action, advice)

    record_decision(http_request, phi_entities, action)

    return GatewayResponse(
        original_text=request.text,
        masked_text=masked_text,
        phi_detected=phi_entities,
        confidentiality=hcs["confidentiality"],
        sensitivity=hcs["sensitivity"],
        policy_action=action,
        llm_action=advice.action if advice else None,
        llm_categories=advice.categories if advice else [],
        llm_reason=advice.reason if advice else None,
    )
@processing.post("/simulate", response_model=SimulationResponse)
def simulate_request(request: SimulationRequest, http_request: Request = None):
    """Local-only round trip. Omit simulated_response to echo the masked note.

    BLOCK skips response processing. Mappings never leave this request handler.
    No cloud service is called.
    """
    entities = detect_phi(request.text)
    hcs = classify_hcs(request.text, entities)
    action = evaluate_policy(hcs["confidentiality"], hcs["sensitivity"])
    action = stricter(action, get_advice(request.text))
    record_decision(http_request, entities, action)
    masked_text, mapping = mask_phi_with_mapping(request.text, entities)
    try:
        if action == "BLOCK":
            return SimulationResponse(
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
            masked_text=masked_text, policy_action=action,
            simulated_response=response_text, restored_text=restored_text,
            unresolved_tokens=unresolved,
        )
    finally:
        mapping.clear()


app.include_router(processing)
app.mount('/app', frontend, name='frontend')
