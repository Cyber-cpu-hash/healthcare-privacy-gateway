"""Versioned demo routing policy; this is not a legal authorization engine."""
import hashlib
import json
import os
from pathlib import Path
from typing import Literal

import regex
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.text_security import classification_text


class PolicyUnavailable(Exception):
    pass


class Rule(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)
    id: str = Field(pattern=r'^[A-Z][A-Z0-9_]{0,63}$')
    description: str = Field(min_length=1, max_length=300)
    action: Literal['BLOCK', 'MASK']
    match: Literal['pattern', 'entity_type']
    value: str = Field(min_length=1, max_length=1000)
    category: str | None = Field(default=None, pattern=r'^[A-Z][A-Z0-9_]{0,63}$')

    @model_validator(mode='after')
    def valid_match(self):
        if self.match == 'pattern':
            if self.action != 'BLOCK':
                raise ValueError('Topic patterns support whole-request blocking only')
            if not self.category:
                raise ValueError('Pattern rules require a category')
            regex.compile(self.value)
        elif not regex.fullmatch(r'[A-Z][A-Z0-9_]{0,63}', self.value):
            raise ValueError('Invalid entity type')
        if self.id.startswith('SYSTEM_'):
            raise ValueError('Reserved rule ID')
        return self


class Policy(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)
    version: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
    approved_contexts: list[Literal['analyze:local', 'simulate:local', 'generate:openai', 'generate:bedrock', 'chat:openai']] = Field(min_length=1, max_length=5)
    rules: list[Rule] = Field(min_length=1, max_length=32)

    @model_validator(mode='after')
    def unique_ids(self):
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError('Duplicate rule ID')
        if len(set(self.approved_contexts)) != len(self.approved_contexts):
            raise ValueError('Duplicate context')
        return self


class PolicyDecision(BaseModel):
    version: str
    sha256: str
    action: Literal['BLOCK', 'MASK', 'ALLOW']
    matched_rule_ids: list[str]
    context: str
    sensitivity: list[str] = Field(default_factory=list)


def load_policy():
    path = Path(os.environ.get('GATEWAY_POLICY_FILE', str(Path(__file__).with_name('privacy_policy.json'))))
    try:
        with path.open('rb') as source:
            raw = source.read(65537)
        if len(raw) > 65536:
            raise ValueError('Oversized policy')
        def unique_keys(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate JSON key')
                result[key] = value
            return result
        policy = Policy.model_validate(json.loads(raw, object_pairs_hook=unique_keys))
        return policy, hashlib.sha256(raw).hexdigest()
    except Exception:
        raise PolicyUnavailable() from None


def matching_rules(policy, text, entities):
    # Unicode word characters include connector punctuation (notably '_').
    # Treat these as separators too, so HIV_positive and substance_use_disorder
    # match the same rules as their space-separated forms. Original PHI offsets
    # and text used for masking/restoration remain untouched.
    normalized = regex.sub(r'\p{Pc}+', ' ', classification_text(text))
    words = ' '.join(regex.findall(r'\w+', normalized))
    kinds = {kind for entity in entities for kind in entity.get('source_entity_types', [entity['entity_type']])}
    try:
        return [rule for rule in policy.rules if (
            regex.search(rule.value, words, timeout=0.02) is not None
            if rule.match == 'pattern' else rule.value in kinds)]
    except Exception:
        raise PolicyUnavailable() from None


def contains_ssn(text):
    """Conservative SSN format/context check, independent of model labels."""
    normalized = classification_text(text)
    # Include Unicode decimal digits and hyphens. Invalid example numbers still
    # block: an SSN disclosure policy is not an SSN validity checker.
    formatted = r'(?<!\w)\d{3}[\s\p{Pd}]+\d{2}[\s\p{Pd}]+\d{4}(?!\w)'
    labeled = r'\b(?:ssn|social[\s_-]+security(?:[\s_-]+number)?)\b[\s:#=\p{Pd}]{0,16}\d{9}(?!\w)'
    return bool(regex.search(formatted, normalized, timeout=0.02)
                or regex.search(labeled, normalized, timeout=0.02))


def decide(text, entities, workflow, destination):
    policy, digest = load_policy()
    context = f'{workflow}:{destination}'
    if context not in policy.approved_contexts:
        return PolicyDecision(version=policy.version, sha256=digest, action='BLOCK',
                              matched_rule_ids=['SYSTEM_CONTEXT_DENIED'], context='unapproved')
    matches = matching_rules(policy, text, entities)
    ids = [rule.id for rule in matches]
    kinds = {kind for entity in entities for kind in entity.get('source_entity_types', [entity['entity_type']])}
    mandatory_ssn_block = contains_ssn(text) or 'US_SSN' in kinds
    if mandatory_ssn_block:
        ids.append('SYSTEM_BLOCK_SSN')
    # Unconditional safety floor: identifiers cannot be allowed through by config.
    if entities:
        ids.append('SYSTEM_MASK_IDENTIFIERS')
    action = 'BLOCK' if mandatory_ssn_block or any(rule.action == 'BLOCK' for rule in matches) else 'MASK' if matches or entities else 'ALLOW'
    return PolicyDecision(version=policy.version, sha256=digest, action=action,
                          matched_rule_ids=ids or ['SYSTEM_ALLOW_APPROVED'], context=context,
                          sensitivity=list(dict.fromkeys(rule.category for rule in matches if rule.category)))


def evaluate_policy(confidentiality: str, sensitivity: list):
    """Legacy conservative helper; live routing uses decide() and trusted context."""
    return 'BLOCK' if confidentiality == 'V' or sensitivity else 'MASK' if confidentiality == 'R' else 'ALLOW'
