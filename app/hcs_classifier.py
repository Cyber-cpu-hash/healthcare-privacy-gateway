def classify_hcs(text: str, phi_entities: list):

    text_lower = text.lower()

    confidentiality = "N"
    sensitivity = []

    # Get all detected PHI entity types
    entity_types = [
        entity["entity_type"]
        for entity in phi_entities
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

    # Medical Record Number
    if "MEDICAL_RECORD_NUMBER" in entity_types:
        confidentiality = "R"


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