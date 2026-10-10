"""Synthetic subject-only comparison; run on the Ollama host."""
import argparse
import json
import time
import urllib.request
from pathlib import Path
from local_classifier_smoke import CASES

parser = argparse.ArgumentParser()
parser.add_argument('--output', required=True)
parser.add_argument('--model', default='gemma3:1b')
parser.add_argument('--threads', type=int, choices=[1, 2], default=1)
args = parser.parse_args()
results = []
for name, note, expected, _ in CASES[:8]:
    prompt = ('Classify the subjects in this note. Reply with exactly one word: human, animal, mixed, or uncertain. '
              'Mixed means both human and animal subjects or donor material. If species is not stated, use uncertain.\nNote: ' + note)
    payload = {'model': args.model, 'stream': False,
               'messages': [{'role': 'user', 'content': prompt}],
               'options': {'num_ctx': 2048, 'num_predict': 32, 'num_thread': args.threads, 'temperature': 0}, 'keep_alive': '60s'}
    start = time.monotonic()
    request = urllib.request.Request('http://127.0.0.1:11434/api/chat', data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=90) as response:
        answer = json.load(response)['message']['content'].strip()
    row = {'case': name, 'expected': expected, 'actual': answer, 'correct': answer.lower().strip('. \n') == expected, 'seconds': round(time.monotonic() - start, 2)}
    results.append(row)
    print(json.dumps(row), flush=True)
Path(args.output).write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
