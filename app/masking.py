def resolve_overlaps(entities: list):
    """Keep highest-scoring nonoverlapping detections, in text order.

    Equal scores prefer longer spans, then earlier starts and entity names.
    Only overlap with a retained detection causes a candidate to be dropped.
    """
    ranked = sorted(entities, key=lambda item: (
        -item.get("score", 0),
        -(item["end"] - item["start"]),
        item["start"],
        item["entity_type"],
    ))
    retained = []
    for candidate in ranked:
        if not any(
            candidate["start"] < kept["end"]
            and kept["start"] < candidate["end"]
            for kept in retained
        ):
            retained.append(candidate)
    return sorted(retained, key=lambda item: item["start"])


def mask_phi(text: str, entities: list):
    """Mask retained detections using their original spans."""
    for entity in entities:
        start, end = entity["start"], entity["end"]
        if not 0 <= start < end <= len(text):
            raise ValueError("PHI span must be within the original text")

    masked_text = text
    counters = {}
    for group in reversed(resolve_overlaps(entities)):
        entity_type = group["entity_type"]
        counters[entity_type] = counters.get(entity_type, 0) + 1
        replacement = f"[{entity_type}_{counters[entity_type]:03}]"
        masked_text = (
            masked_text[:group["start"]] + replacement + masked_text[group["end"]:]
        )
    return masked_text
