"""Extractive chat answers: server-verified complete source sentences only.

This checks provenance, not truth, clinical validity, or relevance. Assistant
history is never evidence, and model-written clinical prose is never displayed.
"""
import json
import re
from copy import deepcopy

INSUFFICIENT = 'The approved conversation does not contain enough information to answer that.'
SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'status': {'type': 'string', 'enum': ['answered', 'insufficient_information']},
        'evidence': {'type': 'array', 'maxItems': 4, 'items': {
            'type': 'object', 'additionalProperties': False,
            'properties': {'source_id': {'type': 'string'}, 'quote': {'type': 'string'}},
            'required': ['source_id', 'quote']}},
    },
    'required': ['status', 'evidence'],
}


def sources(messages):
    return {f'U{index // 2 + 1}': message['content']
            for index, message in enumerate(messages) if message['role'] == 'user'}


def sentences(text):
    # Complete sentences/lines retain negation and units. Never authorize an
    # arbitrary substring such as "chest pain" inside "No chest pain".
    return [part.strip() for part in re.split(r'(?<=[.!?])\s+|\n+', text) if part.strip()]


def answer_schema(messages):
    """Constrain quote generation to bounded exact source units, not free text.

    Source pairing is still checked locally. The API enum is convenience, not
    the trust boundary. The total serialized schema is charged to input budget.
    """
    schema = deepcopy(SCHEMA)
    quotes = list(dict.fromkeys(sentence for text in sources(messages).values()
                               for sentence in sentences(text) if len(sentence) <= 1200))
    schema['properties']['evidence']['items']['properties']['quote']['enum'] = quotes[:200] or ['']
    schema['properties']['evidence']['items']['properties']['source_id']['enum'] = list(sources(messages)) or ['U1']
    return schema


def verify_answer(raw, messages):
    def fallback(status):
        return INSUFFICIENT, {'status': status, 'source_ids': [], 'excerpt_count': 0}
    try:
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate key')
                result[key] = value
            return result
        answer = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(answer, dict) or set(answer) != {'status', 'evidence'}:
            raise ValueError()
        evidence = answer['evidence']
        if not isinstance(evidence, list) or len(evidence) > 4:
            raise ValueError()
        if answer['status'] == 'insufficient_information' and not evidence:
            return fallback('insufficient_information')
        if answer['status'] != 'answered' or not evidence:
            raise ValueError()
        approved = {source: sentences(text) for source, text in sources(messages).items()}
        excerpts, ids, seen = [], [], set()
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {'source_id', 'quote'}:
                raise ValueError()
            source, quote = item['source_id'], item['quote']
            if (not isinstance(source, str) or not isinstance(quote, str)
                    or not 1 <= len(quote) <= 1200 or quote not in approved.get(source, [])):
                raise ValueError()
            if (source, quote) in seen:
                raise ValueError()
            seen.add((source, quote)); excerpts.append(quote); ids.append(source)
        reply = '\n\n'.join(excerpts)
        if len(reply) > 3200:
            raise ValueError()
        return reply, {'status': 'verified_excerpts', 'source_ids': list(dict.fromkeys(ids)),
                       'excerpt_count': len(excerpts)}
    except (ValueError, TypeError, RecursionError):
        return fallback('rejected_evidence')
