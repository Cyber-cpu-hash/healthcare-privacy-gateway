import re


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
    """Compatibility helper for callers that only need masked text."""
    masked_text, mapping = mask_phi_with_mapping(text, entities)
    mapping.clear()
    return masked_text


def mask_phi_with_mapping(text: str, entities: list):
    """Return masked text and a new, request-local token-to-value mapping.

    The caller owns the mapping and must discard it after restoration.
    Tokens are assigned in text order and reused for identical type/value pairs.
    """
    for entity in entities:
        start, end = entity["start"], entity["end"]
        if not 0 <= start < end <= len(text):
            raise ValueError("PHI span must be within the original text")

    counters = {}
    mapping = {}
    tokens_by_value = {}
    parts = []
    cursor = 0
    for group in resolve_overlaps(entities):
        entity_type = group["entity_type"]
        value = text[group["start"]:group["end"]]
        key = (entity_type, value)
        if key not in tokens_by_value:
            while True:
                counters[entity_type] = counters.get(entity_type, 0) + 1
                token = f"[{entity_type}_{counters[entity_type]:03}]"
                # Do not reinterpret a literal placeholder already in the input.
                if token not in text:
                    break
            tokens_by_value[key] = token
            mapping[token] = value
        parts.extend((text[cursor:group["start"]], tokens_by_value[key]))
        cursor = group["end"]
    parts.append(text[cursor:])
    return "".join(parts), mapping


def restore_phi(text: str, mapping: dict[str, str]):
    """Restore exact known tokens once; report unrecognized bracketed markers.

    Bracketed response text is conservatively flagged, including altered tokens.
    Substitution is single-pass so original values cannot trigger replacements.
    """
    unresolved = []

    def replace(match):
        token = match.group(0)
        if token in mapping:
            return mapping[token]
        if token not in unresolved:
            unresolved.append(token)
        return token

    restored = re.sub(r"\[[^\[\]\r\n]*\]", replace, text)
    return restored, unresolved
