"""Narrow recognizer corrections, never whole-note or whole-entity exemptions."""
import re


def exclude_false_positive(text, entity):
    start, end = entity['start'], entity['end']
    value = text[start:end]
    kind = entity['entity_type']
    if kind == 'DATE_TIME' and value.lower() == 'daily':
        # Only ordinary dose + medication-frequency syntax. Do not ignore DOBs,
        # calendar dates, relative dates, or arbitrary standalone temporal text.
        before = text[max(0, start - 64):start]
        if re.search(r'\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|units?)\s+(?:(?:once|twice)\s+)?$', before, re.I):
            return True
    if kind == 'US_DRIVER_LICENSE' and value == 'B6' and entity['score'] <= 0.3:
        # Only the observed short suffix inside a specifically named mouse
        # specimen. No generic animal claim can exempt names, MRNs or contacts.
        for match in re.finditer(r'\bMouse\s+#\d{1,6}-B6\b', text):
            if end == match.end() and start == end - 2:
                prefix = text[max(0, match.start()-100):match.start()]
                if (re.search(r'\b(?:animal[- ]only|animal study|animal research|specimen)\b', prefix, re.I)
                        and not re.search(r'\b(?:patient|mrn|ssn|passport|licen[cs]e)\b', prefix, re.I)):
                    return True
    return False
