from fastapi import FastAPI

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
from app.masking import mask_phi_with_mapping, restore_phi


app = FastAPI(
    title="Healthcare Privacy Gateway",
    description="PHI detection and HCS classification gateway",
    version="0.2.0"
)


@app.get("/")
def health_check():

    return {
        "status": "running",
        "service": "Healthcare Privacy Gateway"
    }


@app.post(
    "/analyze",
    response_model=GatewayResponse
)
def analyze_request(
    request: ClinicalRequest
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

    return GatewayResponse(
        original_text=request.text,
        masked_text=masked_text,
        phi_detected=phi_entities,
        confidentiality=hcs["confidentiality"],
        sensitivity=hcs["sensitivity"],
        policy_action=action
    )


@app.post("/simulate", response_model=SimulationResponse)
def simulate_request(request: SimulationRequest):
    """Local-only round trip. Omit simulated_response to echo the masked note.

    BLOCK skips response processing. Mappings never leave this request handler.
    No cloud service is called.
    """
    entities = detect_phi(request.text)
    hcs = classify_hcs(request.text, entities)
    action = evaluate_policy(hcs["confidentiality"], hcs["sensitivity"])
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
        return SimulationResponse(
            masked_text=masked_text, policy_action=action,
            simulated_response=response_text, restored_text=restored_text,
            unresolved_tokens=unresolved,
        )
    finally:
        mapping.clear()
