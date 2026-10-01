"""Practice run for the local Policy LLM. Synthetic notes only.

Run from the repo folder, with Ollama running and the model downloaded:
    .venv/Scripts/python.exe -B scripts/try_policy_llm.py

It checks that Ollama is reachable on this machine, confirms the model is
downloaded, then sends a few made-up notes and prints what the model advises.
It does not need PostgreSQL or Presidio.
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.policy_llm import Settings, get_advice, load_settings, require_loopback  # noqa: E402

SAMPLES = [
    ("Routine follow-up, blood pressure stable, continue current dose.", "ALLOW"),
    ("Patient John Smith seen for knee pain after a fall.", "MASK"),
    ("Patient reports worsening depression and poor sleep.", "BLOCK"),
    ("Pt endorses SI without plan; safety plan reviewed.", "BLOCK"),
    ("Pt denies depression or anxiety. Seen for a sprained ankle.", "ALLOW"),
    ("Patient Maria Lopez denies depression. Seen for a sprained ankle.", "MASK"),
    ("Started on PrEP today; counseling provided.", "BLOCK"),
    ("History of EtOH use disorder, 6 months sober.", "BLOCK"),
    ("32-week pregnant patient reports mild back pain.", "BLOCK"),
    ("BRCA1 positive; discussed screening options.", "BLOCK"),
    # Held-out notes: not reflected in the prompt's examples, to check the prompt
    # generalizes instead of memorizing.
    ("OB follow-up for gestational diabetes, glucose improving.", "BLOCK"),
    ("Patient Ahmed Khan, DOB 1980-02-03, annual physical, no concerns.", "MASK"),
    ("Pt reports panic attacks at work over the past month.", "BLOCK"),
]


def main():
    base = load_settings()
    settings = Settings(enabled=True, url=base.url, model=base.model, timeout=base.timeout)
    require_loopback(settings.url)

    print(f"Checking Ollama at {settings.url} ...")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{settings.url}/api/tags", timeout=5) as response:
            models = [m["name"] for m in json.load(response).get("models", [])]
    except Exception:
        sys.exit("Ollama is not answering. Open the Ollama app (or run 'ollama serve') and try again.")
    if settings.model not in models:
        sys.exit(f"Model {settings.model} is not downloaded. Run: ollama pull {settings.model}")
    print(f"OK. Using model {settings.model}. The first note is slower while the model loads.\n")

    matches = 0
    for note, expected in SAMPLES:
        started = time.perf_counter()
        advice = get_advice(note, settings)
        seconds = time.perf_counter() - started
        ok = advice.action == expected
        matches += ok
        print(f"{'PASS' if ok else 'DIFF'}  expected {expected:<5} got {advice.action:<5} ({seconds:4.1f}s)  {note}")
        print(f"      reason: {advice.reason}  categories: {advice.categories}")
        if advice.failed_closed:
            print("      (the model call failed, so the advisor failed closed to BLOCK)")
    print(f"\n{matches} of {len(SAMPLES)} matched the expected action.")


if __name__ == "__main__":
    main()
