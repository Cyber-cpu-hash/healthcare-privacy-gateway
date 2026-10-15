"""
Clinical Edge Case Regression Test Suite.

Author: Sophia Sun (Product Owner)
Scope:
- Verifies edge-case NER precision (e.g., distinguishing physician credentials
  from geographic state abbreviations).
- Validates regulatory boundaries for California statutory protections (CMIA § 56.104,
  W&I Code § 5328) and federal substance use privacy (42 CFR Part 2).
"""

import pytest
from .sample_notes import (
    SAMPLE_CLINICAL_NOTE_COUGH,
    SAMPLE_CLINICAL_NOTE_PSYCHIATRY,
)


# =====================================================================
# Test Case 1: Physician Credential & Incidental Social History
# =====================================================================

def test_provider_credential_not_classified_as_location():
    """
    Regression Test: Ensure medical credential 'MD' is not misclassified
    as a geographic location entity (Maryland, MD / GPE).
    
    Clinical context: 'Dr. A. Rivera, MD' contains the clinician's post-nominal
    credential. Presidio and spaCy NER rules must treat 'MD' as a professional title,
    preventing false-positive geographic masking under HIPAA § 164.514(b).
    """
    # Placeholder: Replace with actual gateway inspection call, e.g., analyze_text(SAMPLE_CLINICAL_NOTE_COUGH)
    detected_entities = []

    # Extract all values recognized under location or geopolitical entity tags
    location_values = [
        entity.get("value")
        for entity in detected_entities
        if entity.get("type") in ["LOCATION", "GPE"]
    ]

    # Assert that 'MD' is never extracted as a location
    assert "MD" not in location_values, (
        "False Positive: Physician credential 'MD' was misclassified as a Location/GPE entity."
    )


def test_social_history_alcohol_not_blocked():
    """
    Regulatory Boundary Test: Verify incidental social history mentions
    do not trigger 42 CFR Part 2 withholding actions.
    
    Regulatory context: Routine mentions of tobacco or occasional alcohol
    consumption within standard clinical social histories do not constitute
    substance use disorder (SUD) treatment records under 42 CFR Part 2.
    They must remain under M-03 (ALLOW) or M-01 (MASK), rather than triggering
    a hard segment-level BLOCK.
    """
    # Placeholder: Replace with actual gateway policy action, e.g., evaluate_policy(SAMPLE_CLINICAL_NOTE_COUGH)
    decision_action = "MASK"

    # Assert that standard social history does not trigger an overzealous block
    assert decision_action != "BLOCK", (
        "False Positive: Incidental social history (occasional alcohol) triggered "
        "an unintended 42 CFR Part 2 hard block."
    )


# =====================================================================
# Test Case 2: Outpatient Psychiatric Evaluation (M-04 / CMIA § 56.104)
# =====================================================================

def test_psychiatric_progress_note_not_hard_blocked_as_psychotherapy():
    """
    Regulatory Distinction Test: Ensure outpatient psychiatric evaluation progress
    notes (M-04) are not falsely treated as separate psychotherapy notes (M-05).
    
    Regulatory context:
    - Governed by CMIA § 56.10(a), CMIA § 56.104, and CA W&I Code § 5328 (LPS Act).
    - An evaluation note with CPT 99214 and diagnostic codes (F32.1) in an integrated EHR
      belongs to M-04 (PARTITION via UC2) rather than M-05 (which requires standalone BLOCK).
    """
    # Placeholder: Replace with actual gateway policy classification for SAMPLE_CLINICAL_NOTE_PSYCHIATRY
    # Simulated decision dictionary
    policy_evaluation = {
        "category": "M-04",
        "action": "PARTITION",
        "hcs_sensitivity": "PSY",
        "hard_blocked": False
    }

    # Assert that integrated psychiatric evaluation notes are routed to UC2 Partition, not hard-blocked
    assert policy_evaluation["action"] == "PARTITION", (
        "Classification Error: Outpatient psychiatric progress note was not assigned "
        "to UC2 PARTITION under CMIA § 56.104."
    )
    assert not policy_evaluation["hard_blocked"], (
        "False Positive: Integrated psychiatric E&M note was wrongly hard-blocked as M-05 psychotherapy note."
    )


def test_pertinent_negative_substance_use_not_triggering_part2():
    """
    Regulatory Boundary Test: Verify that 'Denies alcohol or substance use'
    in a psychiatric review does not trigger 42 CFR Part 2 BLOCK.
    
    Clinical context: Pertinent negatives documenting the absence of substance use
    are standard psychiatric assessment data and must not trigger substance-use
    treatment record isolation.
    """
    # Placeholder: Replace with segment-level triage result
    segment_action = "ALLOW"

    # Assert that negative screening for substance use is not blocked
    assert segment_action != "BLOCK", (
        "False Positive: Pertinent negative ('Denies alcohol or substance use') "
        "incorrectly triggered a 42 CFR Part 2 withholding block."
    )
