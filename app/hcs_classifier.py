from app.policy_engine import load_policy, matching_rules


def classify_hcs(text: str, phi_entities: list, sensitivity=None):
    # Legacy display labels for the demo only. Routing is a separate decision;
    # these are not a validated jurisdiction-specific HL7 classification profile.
    if sensitivity is None:
        policy, _ = load_policy()
        sensitivity = list(dict.fromkeys(rule.category for rule in matching_rules(policy, text, phi_entities) if rule.category))
    kinds = {kind for entity in phi_entities for kind in entity.get('source_entity_types', [entity['entity_type']])}
    confidentiality = 'V' if sensitivity or 'US_SSN' in kinds else 'R' if phi_entities else 'N'
    return {'confidentiality': confidentiality, 'sensitivity': sensitivity}
