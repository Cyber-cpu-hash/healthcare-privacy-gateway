from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer
)

analyzer = AnalyzerEngine()

# Example MRN pattern:
# MRN: 12345678
# MRN 12345678
mrn_pattern = Pattern(
    name="mrn_pattern",
    regex=r"\bMRN[:\s-]*\d{6,10}\b",
    score=0.85
)

mrn_recognizer = PatternRecognizer(
    supported_entity="MEDICAL_RECORD_NUMBER",
    patterns=[mrn_pattern]
)

analyzer.registry.add_recognizer(mrn_recognizer)


def detect_phi(text: str):

    results = analyzer.analyze(
        text=text,
        language="en"
    )

    entities = []

    for result in results:

        value = text[result.start:result.end]

        entities.append({
            "entity_type": result.entity_type,
            "value": value,
            "start": result.start,
            "end": result.end,
            "score": round(result.score, 3)
        })

    return entities

def mask_phi(text: str, entities: list):

    masked_text = text

    counters = {}

    # Work from the end of the string backward
    entities_sorted = sorted(
        entities,
        key=lambda x: x["start"],
        reverse=True
    )

    for entity in entities_sorted:

        entity_type = entity["entity_type"]

        counters[entity_type] = (
            counters.get(entity_type, 0) + 1
        )

        replacement = (
            f"[{entity_type}_{counters[entity_type]:03}]"
        )

        start = entity["start"]
        end = entity["end"]

        masked_text = (
            masked_text[:start]
            + replacement
            + masked_text[end:]
        )

    return masked_text

