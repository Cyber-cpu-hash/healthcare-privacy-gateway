"""Local operational warmup/readiness command; never accepts clinical input."""
import http.client
import json
import os
import sys

from app import privacy_advisor as advisor
from app.detector_config import configured_detector, DetectorConfigurationError


def ready():
    connection = http.client.HTTPConnection('127.0.0.1', 11434, timeout=3)
    try:
        connection.request('GET', '/api/ps')
        response = connection.getresponse()
        body = response.read(advisor.MAX_RESPONSE_BYTES + 1)
        if response.status != 200 or len(body) > advisor.MAX_RESPONSE_BYTES:
            return False
        models = json.loads(body).get('models', [])
        return any(item.get('name') == advisor.MODEL
                   and item.get('context_length') == advisor.INFERENCE_OPTIONS['num_ctx']
                   and type(item.get('size_vram')) is int and item['size_vram'] > 0
                   for item in models)
    except Exception:
        return False
    finally:
        connection.close()


def main(check_only=False):
    try:
        detector = configured_detector()
    except DetectorConfigurationError:
        print('PHI detector configuration invalid; explicitly set PHI_DETECTOR.')
        return 1
    enabled = os.environ.get('LOCAL_PRIVACY_ADVISORY_ENABLED', 'false')
    if enabled == 'false':
        print('Local privacy review disabled.')
        return 0
    if enabled != 'true':
        print('Local privacy review configuration invalid.')
        return 1
    if not check_only:
        if detector == 'local_llm':
            from app.llm_phi import detect
            try:
                entities, _ = detect('Synthetic patient Jane Doe. Email jane.doe@example.com.',
                                     reserve=lambda: 'reserved')
                if not any(item['value'] == 'jane.doe@example.com' for item in entities):
                    raise ValueError('Synthetic identifier missed')
            except Exception:
                print('Local PHI detection warmup unavailable.')
                return 1
            if not ready():
                print('Configured local privacy model is not GPU-ready.')
                return 1
            print('Configured local PHI detector is GPU-ready.')
            return 0
        # Real schema/prompt/inference path with a fixed synthetic note.
        note = 'Human patient attended routine follow-up. No further details provided.'
        result = advisor.review(note, note)
        if result.status != 'complete':
            print('Local privacy warmup unavailable.')
            return 1
    if not ready():
        print('Configured local privacy model is not GPU-ready.')
        return 1
    print('Configured local privacy model is GPU-ready.')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--check']):
        raise SystemExit('Usage: python -m app.warm_local_model [--check]')
    raise SystemExit(main(check_only=sys.argv[1:] == ['--check']))
