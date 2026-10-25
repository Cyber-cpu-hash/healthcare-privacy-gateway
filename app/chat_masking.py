"""Conversation-stable tokens without retaining raw transcript copies."""
import re
from app.bedrock import GenerationError
from app.masking import resolve_overlaps

RESERVED_TOKEN = re.compile(r'\[[A-Za-z][A-Za-z_]*_[0-9]{3,}\]')
MAX_MAPPING_BYTES = 65536


def assemble(messages):
    offsets, cursor = [], 0
    for message in messages:
        offsets.append((cursor, cursor + len(message['content'])))
        cursor += len(message['content']) + 2
    return '\n\n'.join(message['content'] for message in messages), offsets


def mask_messages(messages, findings, existing_mapping):
    original, offsets = assemble(messages)
    mapping = dict(existing_mapping)
    spans = list(findings)
    # Keep previously assigned identities masked even if today's detector misses
    # or relabels them. No fuzzy-name matching or guessed identity merging.
    for token, value in mapping.items():
        kind = token[1:-1].rsplit('_', 1)[0]
        for match in re.finditer(re.escape(value), original):
            spans.append({'entity_type': kind, 'value': value, 'start': match.start(),
                          'end': match.end(), 'score': 1.0})
    spans = [{**item, 'value': original[item['start']:item['end']]}
             for item in resolve_overlaps(spans)]
    for item in spans:
        if not any(start <= item['start'] < item['end'] <= end for start, end in offsets):
            raise GenerationError('CHAT_CONTEXT_AMBIGUOUS', 422)
    by_value = {value: token for token, value in mapping.items()}
    masked = []
    for message, (start, end) in zip(messages, offsets):
        parts, cursor = [], start
        for item in spans:
            if not start <= item['start'] < end:
                continue
            value, kind = item['value'], item['entity_type']
            token = by_value.get(value)
            if token is None:
                index = 1
                while True:
                    token = f'[{kind}_{index:03}]'
                    if token not in mapping and token not in original:
                        break
                    index += 1
                mapping[token] = value
                by_value[value] = token
            parts.extend((original[cursor:item['start']], token))
            cursor = item['end']
        parts.append(original[cursor:end])
        masked.append({'role': message['role'], 'content': ''.join(parts)})
    if len(mapping) > 512 or sum(len(k.encode()) + len(v.encode()) for k, v in mapping.items()) > MAX_MAPPING_BYTES:
        raise GenerationError('CHAT_CONTEXT_LIMIT', 422)
    return masked, mapping, spans
