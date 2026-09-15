from fastapi import FastAPI

from app.models import (
    ClinicalRequest,
    GatewayResponse
)

from app.phi_detector import (
    detect_phi,
    mask_phi
)

from app.hcs_classifier import classify_hcs

from app.policy_engine import evaluate_policy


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