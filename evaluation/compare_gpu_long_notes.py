"""Synthetic long-note checks using the same production advisory function."""
import json
import os
from pathlib import Path
from app.privacy_advisor import ALLOWED_MODELS, review
from evaluation.test_local_context_capacity import note_pair


def main():
    os.environ['LOCAL_PRIVACY_ADVISORY_ENABLED'] = 'true'
    rows = []
    for model in sorted(ALLOWED_MODELS):
        for length, position in [(5000, 'middle'), (20000, 'start'), (20000, 'middle'), (20000, 'end')]:
            pair = note_pair(length, position)
            result = review(pair['original'], pair['masked'], model).model_dump()
            row = {'model': model, 'characters': length, 'position': position,
                   'expected': {'sensitive_domains': ['hiv'], 'residual_identifiers': True},
                   'advisory': result}
            rows.append(row)
            Path('/tmp/gpu-long-notes-2026-10-17.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
            print(json.dumps(row), flush=True)


if __name__ == '__main__':
    main()
