"""Clinical edge-case test suite and synthetic evaluation notes (100-case expansion)."""

from .sample_notes import (
    SAMPLE_CLINICAL_NOTE_COUGH,
    SAMPLE_CLINICAL_NOTE_PSYCHIATRY,
    SAMPLE_CLINICAL_NOTE_PRECLINICAL_RAT,
)
from .test_cases_catalog import CATALOG

__all__ = [
    "SAMPLE_CLINICAL_NOTE_COUGH",
    "SAMPLE_CLINICAL_NOTE_PSYCHIATRY",
    "SAMPLE_CLINICAL_NOTE_PRECLINICAL_RAT",
    "CATALOG",
]
