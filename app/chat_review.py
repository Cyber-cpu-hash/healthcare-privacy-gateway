"""Owner-only chat diagnostics. Store offsets, never duplicate raw PHI values."""
MAX_DISPLAY_FINDINGS = 128


def snapshot(originals, comparison, policy, masked=None, guard=None, reply=None, grounding=None):
    start = sum(len(item['content']) + 2 for item in originals[:-1])
    end = start + len(originals[-1]['content'])
    result = {'policy': policy.model_dump(), 'guard': guard,
              'masked_user_message': masked, 'validated_model_response': reply,
              'grounding': grounding, 'scope': 'current_message', 'detectors': {}}
    for name in ('local_llm', 'presidio'):
        source = (comparison or {}).get(name)
        current = [item for item in (source or {}).get('entities', [])
                   if start <= item['start'] < item['end'] <= end]
        result['detectors'][name] = {
            'status': source.get('status', 'complete') if source is not None else 'not_run',
            'count': len(current),
            'entities': [{'entity_type': item['entity_type'], 'score': item['score'],
                          'start': item['start'] - start, 'end': item['end'] - start}
                         for item in current[:MAX_DISPLAY_FINDINGS]]}
    return result


def display(review, original):
    # Return a fresh copy to the authenticated owner. The snapshot keeps offsets.
    return {**review, 'detectors': {name: {**detector, 'entities': [
        {**item, 'value': original[item['start']:item['end']]}
        for item in detector['entities']]}
        for name, detector in review['detectors'].items()}}
