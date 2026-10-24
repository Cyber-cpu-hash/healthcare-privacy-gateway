import re
from app.text_security import validate_note_characters

from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import List, Literal
from uuid import UUID
from app.privacy_advisor import PrivacyAdvisory
from app.policy_engine import PolicyDecision


class ClinicalRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    text: str = Field(min_length=1, max_length=20000)
    research_project: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

    @field_validator("text")
    @classmethod
    def validate_text(cls, value):
        if not value.strip():
            raise ValueError("Blank text is not allowed")
        return validate_note_characters(value)

    @field_validator("research_project")
    @classmethod
    def validate_project(cls, value):
        if value is not None and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is None:
            raise ValueError("Invalid project identifier")
        return value


class AnalysisRequest(ClinicalRequest):
    pass


class GenerationRequest(ClinicalRequest):
    # UUID strings are the JSON wire representation; other fields stay strict.
    operation_id: UUID = Field(strict=False)
    task: Literal["summarize"] = "summarize"


class GenerationResponse(BaseModel):
    detection_comparison: dict | None = None
    privacy_advisory: PrivacyAdvisory | None = None
    policy: PolicyDecision
    masked_text: str
    policy_action: str
    model_response: str | None = None
    restored_text: str | None = None
    unresolved_tokens: List[str] = Field(default_factory=list)
    model_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class SimulationRequest(ClinicalRequest):
    simulated_response: str | None = Field(default=None, max_length=20000)

    @field_validator("simulated_response")
    @classmethod
    def validate_simulated_response(cls, value):
        return validate_note_characters(value) if value is not None else None


class SimulationResponse(BaseModel):
    detection_comparison: dict | None = None
    policy: PolicyDecision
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
    detection_comparison: dict | None = None
    policy: PolicyDecision

    privacy_advisory: PrivacyAdvisory | None = None

    original_text: str

    masked_text: str

    phi_detected: List[PHIEntity]

    confidentiality: str

    sensitivity: List[str]

    policy_action: str
