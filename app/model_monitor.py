"""Periodic synthetic model check; public readiness reads only its bounded result."""
import json
import math
import os
from pathlib import Path
import time

from app import warm_local_model as warmup

STATUS_PATH = Path('/run/gateway-model-monitor/status.json')
MAX_AGE_SECONDS = 480  # Five-minute interval + bounded inference + scheduling margin.


def publish(status):
    value = {'status': status, 'model': warmup.advisor.MODEL, 'checked_at': time.time()}
    temporary = STATUS_PATH.with_suffix('.tmp')
    temporary.write_text(json.dumps(value), encoding='utf-8')
    os.replace(temporary, STATUS_PATH)


def readiness():
    enabled = os.environ.get('LOCAL_PRIVACY_ADVISORY_ENABLED', 'false')
    if enabled == 'false':
        return 'disabled'
    if enabled != 'true':
        return 'unavailable'
    try:
        with STATUS_PATH.open('rb') as handle:
            raw = handle.read(1025)
        if len(raw) > 1024:
            return 'unavailable'
        result = json.loads(raw)
        checked = result['checked_at']
        if type(checked) not in (float, int) or not math.isfinite(checked):
            return 'unavailable'
        if not 0 <= time.time() - checked <= MAX_AGE_SECONDS:
            return 'unavailable'
        if result['model'] != warmup.advisor.MODEL or result['status'] != 'ready':
            return 'unavailable'
        return 'ready'
    except (OSError, ValueError, KeyError, TypeError):
        return 'unavailable'


def main():
    # Keep the last completed check during a probe; stale successes expire even
    # if this process is killed or the timer stops running.
    try:
        enabled = os.environ.get('LOCAL_PRIVACY_ADVISORY_ENABLED', 'false')
        if enabled == 'false':
            status = 'disabled'
        elif enabled == 'true' and warmup.ready() and warmup.main() == 0:
            status = 'ready'
        else:
            status = 'unavailable'
    except Exception:
        status = 'unavailable'
    publish(status)
    print('Local model monitor: ' + status, flush=True)
    return 0 if status in ('ready', 'disabled') else 1


if __name__ == '__main__':
    raise SystemExit(main())
