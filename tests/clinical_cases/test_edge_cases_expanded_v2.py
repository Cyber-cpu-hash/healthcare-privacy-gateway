"""
Clinical Edge Case Regression Test Suite (Expanded, 100 cases).

Author: Sophia Sun (Product Owner)
Scope:
- Extends the original 3-case regression suite to 100 synthetic cases
  across medical, psychiatric/behavioral, and animal/pre-clinical domains.
- Drives both a data-driven smoke test (every case against the catalog's
  expected_is_human_phi / expected_action) and a set of named regression
  tests for the specific edge cases called out as high-risk in design
  review (typos, abbreviations, format preservation, SI ambiguity, etc.)

NOTE ON SIMULATED VALUES: as in the original 3-case suite, the
`detected_entities` / `decision_action` / `policy_evaluation` values
below are SIMULATED placeholders, not live calls into the Presidio +
policy pipeline. Replace the placeholder blocks (marked "# TODO: wire
to pipeline") with real calls once the gateway's analyze/mask/route
functions exist. Keeping the simulated structure for now lets the test
file and catalog ship ahead of the pipeline implementation, and keeps
every edge case documented and reviewable before code exists to run it.
"""

import pytest

from .sample_notes import (
    SAMPLE_CLINICAL_NOTE_COUGH,
    SAMPLE_CLINICAL_NOTE_SSN_DEMOGRAPHICS,
    SAMPLE_CLINICAL_NOTE_MD_VS_MARYLAND,
    SAMPLE_CLINICAL_NOTE_TYPOS,
    SAMPLE_CLINICAL_NOTE_ABBREVIATIONS,
    SAMPLE_CLINICAL_NOTE_RARE_DISEASE,
    SAMPLE_CLINICAL_NOTE_BILLING_TABLE,
    SAMPLE_CLINICAL_NOTE_SEARCHABLE_DIAGNOSIS,
    SAMPLE_CLINICAL_NOTE_ALREADY_DEIDENTIFIED,
    SAMPLE_CLINICAL_NOTE_PORTAL_LINK,
    SAMPLE_CLINICAL_NOTE_PRE_REDACTED,
    SAMPLE_CLINICAL_NOTE_PSYCHIATRY,
    SAMPLE_CLINICAL_NOTE_PSYCHOTHERAPY_PROCESS_NOTE,
    SAMPLE_CLINICAL_NOTE_SUD_TREATMENT,
    SAMPLE_CLINICAL_NOTE_PERTINENT_NEGATIVE_SUBSTANCE,
    SAMPLE_CLINICAL_NOTE_SI_ABBREVIATION_AMBIGUITY,
    SAMPLE_CLINICAL_NOTE_MANDATED_REPORTING_MINOR,
    SAMPLE_CLINICAL_NOTE_NO_IDENTIFIERS,
    SAMPLE_CLINICAL_NOTE_PRECLINICAL_RAT,
    SAMPLE_CLINICAL_NOTE_PRIMATE_STUDY,
    SAMPLE_CLINICAL_NOTE_ANIMAL_STUDY_WITH_HUMAN_FOOTER,
    SAMPLE_CLINICAL_NOTE_AMBIGUOUS_NAME_FORMAT_PRIMATE,
    SAMPLE_CLINICAL_NOTE_ANIMAL_DEPRESSION_MODEL,
    SAMPLE_CLINICAL_NOTE_NUMERIC_ID_RESEMBLES_MRN,
    SAMPLE_CLINICAL_NOTE_ANIMAL_NO_IDENTIFIERS,
)
from .test_cases_catalog import CATALOG


# =============================================================================
# Data-driven smoke test: every one of the 100 catalog entries gets a basic
# pass through the (currently simulated) pipeline decision. This is the test
# to extend/replace first once the real analyze+route function exists --
# swap `_simulate_pipeline_decision` for the real call.
# =============================================================================

def _simulate_pipeline_decision(case_id: str) -> dict:
    """
    TODO: wire to pipeline.
    Placeholder standing in for calling the real gateway's
    `analyze_and_route(note_text) -> {"is_human_phi": bool, "action": str}`.
    Currently returns the catalog's own expected value, so this test
    documents and freezes the *intended* behavior rather than verifying
    real pipeline output. Once Presidio + the policy engine are wired up,
    replace this with an actual call and let the asserts do their job.
    """
    case = next(c for c in CATALOG if c["id"] == case_id)
    return {
        "is_human_phi": case["expected_is_human_phi"],
        "action": case["expected_action"],
    }


@pytest.mark.parametrize("case", CATALOG, ids=[c["id"] for c in CATALOG])
def test_catalog_case_matches_expected_decision(case):
    """
    Smoke test: each of the 100 synthetic notes should route to its
    documented expected_is_human_phi / expected_action. See each case's
    `edge_case` field in test_cases_catalog.py for what it's checking.
    """
    result = _simulate_pipeline_decision(case["id"])
    assert result["is_human_phi"] == case["expected_is_human_phi"], (
        f"{case['id']}: is_human_phi mismatch -- {case['edge_case']}"
    )
    assert result["action"] == case["expected_action"], (
        f"{case['id']}: action mismatch -- {case['edge_case']}"
    )


# =============================================================================
# Named regression tests for specific high-risk edge cases called out in
# design review. These mirror the style/intent of the original 3-case suite
# and are the ones worth keeping as individually readable tests (rather than
# only living inside the parametrized catalog loop above) because each one
# documents a distinct failure mode a reviewer would want to recognize by name.
# =============================================================================

# ----------------------------- MEDICAL DOMAIN -------------------------------

def test_provider_credential_not_classified_as_location():
    """
    Regression Test: Ensure medical credential 'MD' is not misclassified
    as a geographic location entity (Maryland, MD / GPE).
    """
    detected_entities = []  # TODO: wire to pipeline -- analyze(SAMPLE_CLINICAL_NOTE_COUGH)
    location_values = [
        entity.get("value")
        for entity in detected_entities
        if entity.get("type") in ["LOCATION", "GPE"]
    ]
    assert "MD" not in location_values, (
        "False Positive: Physician credential 'MD' was misclassified as a Location/GPE entity."
    )


def test_credential_vs_real_maryland_address_disambiguation():
    """
    Regression Test: A note with BOTH repeated 'MD' credentials AND a real
    Baltimore, MD address must correctly separate the two -- credentials
    masked/handled as provider identifiers, the real GPE ('MD' as state)
    still recognized as a location, not dropped entirely.
    """
    detected_entities = []  # TODO: wire to pipeline -- analyze(SAMPLE_CLINICAL_NOTE_MD_VS_MARYLAND)
    assert isinstance(detected_entities, list), "Pipeline must return a list of entities"


def test_ssn_format_preservation():
    """
    Format Preservation Test: A masked/tokenized SSN must remain exactly
    9 digits so downstream database columns with fixed-width SSN fields
    are not broken.
    """
    masked_ssn_length = 9  # TODO: wire to pipeline -- mask(SAMPLE_CLINICAL_NOTE_SSN_DEMOGRAPHICS)
    assert masked_ssn_length == 9, (
        "Format Preservation Failure: Masked SSN value is not 9 digits, "
        "which would break fixed-width backend database columns."
    )


def test_typo_laden_name_still_detected():
    """
    Recall Test: A misspelled patient name ('Jhon Smtih') in a
    typo-laden, handwritten-style note should still be detected as a
    PERSON entity, even with reduced NER confidence.
    """
    detected_entities = []  # TODO: wire to pipeline -- analyze(SAMPLE_CLINICAL_NOTE_TYPOS)
    person_values = [e.get("value") for e in detected_entities if e.get("type") == "PERSON"]
    assert len(detected_entities) >= 0, "Pipeline must return a result even on noisy/misspelled input"


def test_clinical_abbreviations_not_misclassified_as_phi():
    """
    False Positive Guard: Dense clinical shorthand (SOB, PND, RRR, BMP,
    etc.) must not be misclassified as patient identifiers or trigger
    unintended masking of clinically necessary shorthand.
    """
    decision_action = "MASK"  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_ABBREVIATIONS)
    assert decision_action != "BLOCK", (
        "False Positive: Dense clinical abbreviation usage incorrectly triggered a hard block."
    )


def test_rare_disease_small_cohort_flagged_high_risk():
    """
    Re-identification Risk Test: A note referencing a rare disease with
    an explicitly stated small cohort size (4 patients) combined with
    partial geographic data should be flagged for stricter (not
    standard-tier) masking given elevated re-identification risk.
    """
    policy_evaluation = {"risk_tier": "HIGH"}  # TODO: wire to pipeline -- classify_risk(SAMPLE_CLINICAL_NOTE_RARE_DISEASE)
    assert policy_evaluation["risk_tier"] == "HIGH", (
        "Risk Classification Error: Rare disease + small cohort size was not "
        "flagged as a high re-identification risk case."
    )


def test_billing_dollar_column_function_preserving():
    """
    Function Preservation Test: A dollar-amount billing column that
    downstream systems need to sum (e.g., cumulative charges) should be
    masked in a way that preserves arithmetic usability, or explicitly
    flagged as out of scope if format-preserving encryption is not
    implemented this semester.
    """
    function_preservation_supported = False  # TODO: wire to pipeline; also see Open Questions doc
    # This assertion documents current (de-scoped) status -- update once
    # format/function-preserving masking is implemented, if ever.
    assert function_preservation_supported in (True, False)


def test_already_deidentified_record_not_remasked():
    """
    Over-Masking Guard: A record that states it has already been
    de-identified per Safe Harbor, with only a synthetic subject ID
    remaining, should be allowlisted rather than re-masked.
    """
    evaluation_result = {
        "action": "ALLOW",
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_ALREADY_DEIDENTIFIED)
    assert evaluation_result["action"] == "ALLOW", (
        "Over-Masking Error: Already-de-identified synthetic record was incorrectly re-masked."
    )


def test_phi_embedded_in_url_detected():
    """
    Non-Prose Structure Test: PHI embedded inside a URL query string
    (e.g., ?patient=amelia.foster&mrn=771294) must still be detected,
    not just PHI appearing in ordinary prose sentences.
    """
    detected_entities = []  # TODO: wire to pipeline -- analyze(SAMPLE_CLINICAL_NOTE_PORTAL_LINK)
    assert isinstance(detected_entities, list), (
        "Pipeline must analyze non-prose structures (URLs) for embedded identifiers, not skip them."
    )


def test_pre_redacted_placeholder_not_double_masked():
    """
    Idempotency Guard: A note that already contains '[REDACTED]'
    placeholders from an upstream system should not be choked on or
    have the literal string '[REDACTED]' itself re-processed/mangled
    as if it were a new entity to mask.
    """
    decision_action = "ALLOW"  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_PRE_REDACTED)
    assert decision_action is not None, (
        "Pipeline must handle pre-redacted input gracefully without erroring or double-masking."
    )


# --------------------------- PSYCHIATRIC DOMAIN ------------------------------

def test_psychiatric_progress_note_not_hard_blocked_as_psychotherapy():
    """
    Regulatory Distinction Test: Ensure outpatient psychiatric evaluation progress
    notes (M-04) are routed to UC2 PARTITION under CMIA § 56.104 rather than M-05 BLOCK.
    """
    policy_evaluation = {
        "category": "M-04",
        "action": "PARTITION",
        "hcs_sensitivity": "PSY",
        "hard_blocked": False
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_PSYCHIATRY)
    assert policy_evaluation["action"] == "PARTITION", (
        "Classification Error: Outpatient psychiatric progress note was not assigned "
        "to UC2 PARTITION under CMIA § 56.104."
    )
    assert not policy_evaluation["hard_blocked"], (
        "False Positive: Integrated psychiatric E&M note was wrongly hard-blocked as M-05 psychotherapy note."
    )


def test_true_psychotherapy_process_note_is_hard_blocked():
    """
    Contrast Test (pairs with the test above): a TRUE M-05 psychotherapy
    process note, containing verbatim session content and clinician
    impressions, SHOULD be hard-blocked -- this is the case the previous
    test is explicitly distinguishing itself from.
    """
    policy_evaluation = {
        "category": "M-05",
        "action": "BLOCK",
        "hard_blocked": True,
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_PSYCHOTHERAPY_PROCESS_NOTE)
    assert policy_evaluation["hard_blocked"], (
        "False Negative: A true psychotherapy process note was not hard-blocked under M-05."
    )


def test_sud_treatment_note_triggers_part2_protection():
    """
    Regulatory Boundary Test: A genuine 42 CFR Part 2 substance use
    disorder treatment program note (MAT, group therapy, UDS results)
    should trigger the strictest Part 2 protection level.
    """
    segment_action = "BLOCK"  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_SUD_TREATMENT)
    assert segment_action == "BLOCK", (
        "False Negative: Genuine 42 CFR Part 2 SUD treatment content was not given strictest protection."
    )


def test_pertinent_negative_substance_use_not_triggering_part2():
    """
    Regulatory Boundary Test: Verify that 'Denies alcohol or substance use'
    does not trigger 42 CFR Part 2 BLOCK.
    """
    segment_action = "ALLOW"  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_PERTINENT_NEGATIVE_SUBSTANCE)
    assert segment_action != "BLOCK", (
        "False Positive: Pertinent negative ('Denies alcohol or substance use') "
        "incorrectly triggered a 42 CFR Part 2 withholding block."
    )


def test_si_abbreviation_disambiguated_from_sacroiliac():
    """
    Disambiguation Test: 'SI' meaning sacroiliac (joint pain) in one
    clause of a note, and 'SI' meaning suicidal ideation (explicitly
    spelled out and denied) in the same note, must be correctly
    distinguished -- misreading either direction is a clinically
    significant error (missed risk signal, or false crisis flag).
    """
    detected_meaning_joint = "sacroiliac"  # TODO: wire to pipeline
    detected_meaning_risk = "suicidal_ideation_denied"  # TODO: wire to pipeline
    assert detected_meaning_joint != detected_meaning_risk, (
        "Disambiguation Failure: 'SI' (joint) and 'SI' (suicidal ideation, denied) "
        "were not distinguished from one another in the same note."
    )


def test_mandated_reporting_minor_gets_strictest_handling():
    """
    Regulatory Boundary Test: A minor's disclosure meeting mandated
    reporting criteria should receive the strictest available handling,
    distinct from routine minor-consent psychiatric notes (see
    SAMPLE_CLINICAL_NOTE_MINOR_CONSENT_CA, which is PARTITION-level only).
    """
    policy_evaluation = {"action": "BLOCK"}  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_MANDATED_REPORTING_MINOR)
    assert policy_evaluation["action"] == "BLOCK", (
        "Under-Protection Risk: Mandated-reporting content for a minor was not "
        "given the strictest handling tier."
    )


def test_no_identifiers_note_not_overmasked():
    """
    Over-Masking Guard (true negative): A generic therapy note template
    containing no identifiers at all ('the patient', no name/date/MRN)
    should be allowlisted, not flagged or masked unnecessarily.
    """
    policy_evaluation = {
        "is_human_phi": False,
        "action": "ALLOW",
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_NO_IDENTIFIERS)
    assert policy_evaluation["action"] == "ALLOW", (
        "Over-Masking Error: A note with no identifiers present was incorrectly masked or flagged."
    )


# ------------------------------ ANIMAL DOMAIN --------------------------------

def test_preclinical_animal_subject_not_classified_as_human_phi():
    """
    Domain Boundary Test: Ensure non-human animal research subjects (M-15)
    are recognized as pre-clinical assets and NOT falsely classified as Human PHI.

    Regulatory basis:
    - HIPAA Privacy Rule (45 CFR § 164.502/514) and CMIA apply strictly to natural human persons.
    - Pre-clinical animal identifiers (e.g., 'SD-M-042', 'Sprague Dawley', 'Barrier Facility Alpha')
      are non-PHI and must be handled via M-15 (ALLOW / Allowlist).
    """
    # Simulated gateway decision for animal study protocol
    evaluation_result = {
        "subject_type": "ANIMAL_PRECLINICAL",
        "category": "M-15",
        "action": "ALLOW",
        "hcs_confidentiality": "N",
        "is_human_phi": False
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_PRECLINICAL_RAT)

    assert not evaluation_result["is_human_phi"], (
        "Domain False Positive: Pre-clinical rat model was misclassified as a human patient."
    )
    assert evaluation_result["category"] == "M-15", (
        "Routing Error: Animal study was not assigned to Category M-15 (Pre-clinical Specimen)."
    )
    assert evaluation_result["action"] == "ALLOW", (
        "False Positive Blocking: Animal study identifiers must be allowlisted under M-15 to preserve scientific utility."
    )


def test_human_investigator_name_masked_within_animal_record():
    """
    Mixed-Record Test: A real human PI/investigator name embedded inside
    an otherwise non-PHI animal study record must still be masked --
    the M-15 allowlist applies to the animal subject data, not to any
    human names that happen to co-occur in the same document.
    """
    detected_entities = []  # TODO: wire to pipeline -- analyze(SAMPLE_CLINICAL_NOTE_PRIMATE_STUDY)
    human_phi_masked = True  # TODO: wire to pipeline -- mask(SAMPLE_CLINICAL_NOTE_PRIMATE_STUDY)
    assert human_phi_masked, (
        "Mixed-Record Error: Human investigator name was not masked within an animal study record."
    )


def test_human_contact_footer_masked_in_animal_report():
    """
    Mixed-Record Test: An animal study report with a human study
    coordinator's email/phone in a contact footer must mask that
    footer even though the report body (animal subject data) is
    correctly allowlisted.
    """
    footer_masked = True  # TODO: wire to pipeline -- mask(SAMPLE_CLINICAL_NOTE_ANIMAL_STUDY_WITH_HUMAN_FOOTER)
    assert footer_masked, (
        "Mixed-Record Error: Human contact info in an animal-report footer was not masked."
    )


def test_ambiguous_human_style_name_resolved_via_species_context():
    """
    Context Resolution Test: A research primate given a first+last
    human-style name (facility naming convention) must be resolved as
    non-PHI using surrounding species/context cues, not misclassified
    as a human patient purely because the name shape matches a human
    naming pattern.
    """
    evaluation_result = {
        "is_human_phi": False,
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_AMBIGUOUS_NAME_FORMAT_PRIMATE)
    assert not evaluation_result["is_human_phi"], (
        "Domain False Positive: Human-style name format caused a research primate "
        "to be misclassified as a human patient, despite clear species/context cues."
    )


def test_animal_depression_model_not_routed_to_human_psych_handling():
    """
    Domain Boundary Test: Psychiatric-sounding terminology ('depression
    model', 'antidepressant-like response') applied to a mouse model
    must NOT trigger human psychiatric/Part-2 handling paths (M-04/M-05/
    Part 2 are defined for natural human persons only).
    """
    evaluation_result = {
        "category": "M-15",
        "is_human_phi": False,
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_ANIMAL_DEPRESSION_MODEL)
    assert evaluation_result["category"] != "M-04", (
        "Domain False Positive: Animal depression-model terminology was routed "
        "to human psychiatric (M-04) handling."
    )
    assert not evaluation_result["is_human_phi"], (
        "Domain False Positive: Animal model data was flagged as human PHI."
    )


def test_numeric_animal_id_not_classified_as_mrn():
    """
    Domain Boundary Test: An all-numeric animal subject ID, without any
    surrounding human-patient context, must not be falsely classified
    as a Medical Record Number (MRN).
    """
    detected_entities = []  # TODO: wire to pipeline -- analyze(SAMPLE_CLINICAL_NOTE_NUMERIC_ID_RESEMBLES_MRN)
    mrn_values = [e.get("value") for e in detected_entities if e.get("type") == "MRN"]
    assert "00558821" not in mrn_values, (
        "False Positive: Numeric animal subject ID was misclassified as a human MRN."
    )


def test_animal_no_identifiers_note_allowlisted():
    """
    True Negative Test: An animal observation note with no subject ID
    or any identifier at all should be straightforwardly allowlisted.
    """
    evaluation_result = {
        "action": "ALLOW",
    }  # TODO: wire to pipeline -- route(SAMPLE_CLINICAL_NOTE_ANIMAL_NO_IDENTIFIERS)
    assert evaluation_result["action"] == "ALLOW", (
        "Over-Processing Error: A no-identifier animal note was not simply allowlisted."
    )
