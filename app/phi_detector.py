from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer
)
from app.masking import mask_phi, resolve_overlaps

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
            "score": result.score
        })

    # Resolve with full precision before rounding scores for the response.
    return [
        {**entity, "value": text[entity["start"]:entity["end"]],
         "score": round(entity["score"], 3)}
        for entity in resolve_overlaps(entities)
    ]
