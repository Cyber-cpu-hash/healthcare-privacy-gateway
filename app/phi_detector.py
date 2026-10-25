import unicodedata

import regex
from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer
)
from app.masking import mask_phi, resolve_overlaps
from app.phi_exclusions import exclude_false_positive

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


def normalized_detection_view(text: str):
    """Map compatibility-normalized characters back to whole source graphemes."""
    pieces, spans = [], []
    for match in regex.finditer(r"\X", text):
        piece = unicodedata.normalize("NFKC", match.group())
        pieces.append(piece)
        spans.extend([match.span()] * len(piece))
    return "".join(pieces), spans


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

    normalized, spans = normalized_detection_view(text)
    if normalized != text:
        # Retain original detections too: normalization must never remove coverage.
        for result in analyzer.analyze(text=normalized, language="en"):
            start = spans[result.start][0]
            end = spans[result.end - 1][1]
            entities.append({
                "entity_type": result.entity_type, "start": start, "end": end,
                "value": text[start:end], "score": result.score,
            })

    # Resolve with full precision before rounding scores for the response.
    return [
        {**entity, "value": text[entity["start"]:entity["end"]],
         "score": round(entity["score"], 3)}
        for entity in resolve_overlaps([item for item in entities if not exclude_false_positive(text, item)])
    ]
