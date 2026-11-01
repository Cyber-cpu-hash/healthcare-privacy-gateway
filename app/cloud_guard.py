"""Independent comparison only. Live callers use reference_check, never a veto."""
import re


def reference_check(primary, independent, masked, mapping, detector):
    try:
        result = check(primary, independent, masked, mapping, detector)
        result['status'] = 'findings' if result['status'] == 'blocked' else 'clear'
        return {**result, 'mode': 'reference_only'}
    except Exception:
        # An optional comparison outage must not acquire routing authority.
        return {'status': 'unavailable', 'mode': 'reference_only'}


def uncovered_entities(primary, independent):
    spans = sorted((item['start'], item['end']) for item in primary)
    uncovered = []
    for entity in independent:
        cursor = entity['start']
        for start, end in spans:
            if end <= cursor:
                continue
            if start > cursor:
                break
            cursor = max(cursor, end)
            if cursor >= entity['end']:
                break
        if cursor < entity['end']:
            uncovered.append(entity)
    return uncovered


def check(primary, independent, masked, mapping, detector):
    # Original-span coverage catches omissions even if replacing other values
    # changes NER context. Scores from different detectors are never compared.
    missing = uncovered_entities(primary, independent)
    # Only server-created placeholders are excluded from the second scan.
    # User-supplied bracketed text is still inspected, not blindly allowlisted.
    generated = []
    if mapping:
        pattern = re.compile('|'.join(re.escape(token) for token in mapping))
        generated = [{'start': match.start(), 'end': match.end()} for match in pattern.finditer(masked)]
    # Preserve token context for NER; blanking it can turn nearby ordinary words
    # into false positives. Ignore only detections fully inside generated tokens.
    residual = uncovered_entities(generated, detector(masked))
    return {'status': 'blocked' if missing or residual else 'passed',
            'uncovered_original_count': len(missing), 'residual_count': len(residual)}
