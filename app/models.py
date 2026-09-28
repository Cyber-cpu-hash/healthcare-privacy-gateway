from pydantic import BaseModel
from typing import List


class ClinicalRequest(BaseModel):
    text: str
    research_project: str | None = None


class SimulationRequest(ClinicalRequest):
    simulated_response: str | None = None


class SimulationResponse(BaseModel):
    masked_text: str
    policy_action: str
    simulated_response: str | None
    restored_text: str | None
    unresolved_tokens: List[str]


class PHIEntity(BaseModel):
    entity_type: str
    value: str

    start: int
    end: int

    score: float


class GatewayResponse(BaseModel):

    original_text: str

    masked_text: str

    phi_detected: List[PHIEntity]

    confidentiality: str

    sensitivity: List[str]

    policy_action: str

    # Present only when the local Policy LLM is enabled.
    llm_action: str | None = None
    llm_categories: List[str] = []
    llm_reason: str | None = None
