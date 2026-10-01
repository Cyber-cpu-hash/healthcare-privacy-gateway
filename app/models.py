import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import List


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


def validate_note_characters(value):
    # Preserve exact note contents and PHI offsets; do not strip or normalize.
    if any(unicodedata.category(char) in {"Cc", "Cs"} and char not in "\t\n\r" for char in value):
        raise ValueError("Unsupported control character")
    return value


class SimulationRequest(ClinicalRequest):
    simulated_response: str | None = Field(default=None, max_length=20000)

    @field_validator("simulated_response")
    @classmethod
    def validate_simulated_response(cls, value):
        return validate_note_characters(value) if value is not None else None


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
