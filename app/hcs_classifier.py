from app.text_security import classification_text


def classify_hcs(text: str, phi_entities: list):

    text_lower = classification_text(text)

    confidentiality = "N"
    sensitivity = []

    # Get all detected PHI entity types
    entity_types = [
        kind
        for entity in phi_entities
        for kind in entity.get("source_entity_types", [entity["entity_type"]])
    ]

    # -------------------------------------------------
    # Confidentiality Classification
    # -------------------------------------------------

    # Any detected PHI makes the request Restricted
    if phi_entities:
        confidentiality = "R"

    # More sensitive identifiers
    if "US_SSN" in entity_types:
        confidentiality = "V"

    # Lower-severity identifiers must never downgrade an existing decision.


    # -------------------------------------------------
    # Sensitivity Classification
    # -------------------------------------------------

    mental_health_terms = [
        "depression",
        "anxiety",
        "psychiatric",
        "suicide",
        "bipolar"
    ]

    substance_terms = [
        "opioid",
        "cocaine",
        "alcohol abuse",
        "substance abuse"
    ]

    hiv_terms = [
        "hiv",
        "aids"
    ]


    # Mental Health
    for term in mental_health_terms:
        if term in text_lower:
            sensitivity.append("MENTAL_HEALTH")
            break


    # Substance Use
    for term in substance_terms:
        if term in text_lower:
            sensitivity.append("SUBSTANCE_USE")
            break


    # HIV
    for term in hiv_terms:
        if term in text_lower:
            sensitivity.append("HIV")
            break


    # -------------------------------------------------
    # Increase confidentiality for sensitive data
    # -------------------------------------------------

    if sensitivity and phi_entities:
        confidentiality = "V"


    return {
        "confidentiality": confidentiality,
        "sensitivity": sensitivity
    }
