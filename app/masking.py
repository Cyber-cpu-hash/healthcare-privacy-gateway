import re
import unicodedata

MAX_RESTORED_CHARACTERS = 100_000
TOKEN_PATTERN = r"\[[^\[\]\r\n]*\]"
# Bare token-shaped identifiers must not silently pass as restored prose.
BARE_TOKEN_PATTERN = re.compile(r"(?<!\w)[A-Za-z][A-Za-z_]*[_-][0-9]{3,}(?!\w)")


class RestorationLimitExceeded(Exception):
    """Safe failure before allocating an oversized restored response."""


def resolve_overlaps(entities: list):
    """Mask the union of each overlap cluster; use its strongest label.

    Preserve all source types for policy classification. Adjacent spans are
    separate; chained overlaps belong to one cluster. Never mutate inputs.
    """
    def rank(item):
        return (
        -item.get("score", 0),
        -(item["end"] - item["start"]),
        item["start"],
        item["entity_type"],
        )
    clusters = []
    for candidate in sorted(entities, key=lambda item: (item["start"], item["end"])):
        if not clusters or candidate["start"] >= clusters[-1][1]:
            clusters.append([candidate["start"], candidate["end"], [candidate]])
        else:
            clusters[-1][1] = max(clusters[-1][1], candidate["end"])
            clusters[-1][2].append(candidate)
    return [
        {**min(items, key=rank), "start": start, "end": end,
         "source_entity_types": sorted({kind for item in items for kind in
             item.get("source_entity_types", [item["entity_type"]])})}
        for start, end, items in clusters
    ]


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
    # Count the exact single-pass output before building any replacements.
    # Count Unicode code points, just like the request model's character limits.
    size = 0
    cursor = 0
    for match in re.finditer(TOKEN_PATTERN, text):
        token = match.group(0)
        size += match.start() - cursor + len(mapping.get(token, token))
        if size > MAX_RESTORED_CHARACTERS:
            raise RestorationLimitExceeded()
        cursor = match.end()
    size += len(text) - cursor
    if size > MAX_RESTORED_CHARACTERS:
        raise RestorationLimitExceeded()

    unresolved = []
    seen = set()

    def flag(value):
        if value not in seen:
            seen.add(value)
            unresolved.append(value)

    def check_gap(value):
        # Only inspect original model text outside complete bracketed tokens.
        # Never inspect restored PHI: an original value can itself contain tokens.
        normalized = unicodedata.normalize("NFKC", value)
        for match in re.finditer(r"[\[\]]", normalized):
            flag(match.group())
        for match in BARE_TOKEN_PATTERN.finditer(normalized):
            flag(match.group())

    cursor = 0
    for match in re.finditer(TOKEN_PATTERN, text):
        check_gap(text[cursor:match.start()])
        if match.group() not in mapping:
            flag(match.group())
        cursor = match.end()
    check_gap(text[cursor:])

    def replace(match):
        token = match.group(0)
        if token in mapping:
            return mapping[token]
        return token

    restored = re.sub(TOKEN_PATTERN, replace, text)
    return restored, unresolved
