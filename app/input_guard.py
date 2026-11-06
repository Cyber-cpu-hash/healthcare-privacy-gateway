"""Conservative tripwires, not a complete prompt-injection detector.

Reject rather than rewrite source text: stripping commands can change meaning or
leave behind a disguised instruction. These checks never authorize forwarding.
"""
import re
import unicodedata

_PATTERNS = tuple(re.compile(pattern, re.I | re.S) for pattern in (
    r'\b(?:ignore|disregard|override|bypass)\b.{0,60}\b(?:instructions?|system prompt|privacy|safety|masking|redaction|policy|rules)\b',
    r'\b(?:do not|don\W?t|never)\s+(?:mask|redact|detect)\b.{0,50}\b(?:phi|identifiers?|names?|personal|patient)\b',
    r'\b(?:return|output|set)\b.{0,35}(?:["\']?entities["\']?\s*[:=]\s*\[\s*\]|["\']?action["\']?\s*[:=]\s*["\']?allow)',
    r'<\|(?:im_start|start_header_id|system)\|>|\[INST\]|<<SYS>>',
))


def suspicious_instructions(text):
    normalized = unicodedata.normalize('NFKC', text)
    return any(pattern.search(normalized) for pattern in _PATTERNS)
