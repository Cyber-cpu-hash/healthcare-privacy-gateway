"""Run with python -m evaluation.compare_bedrock; --live explicitly permits calls."""
import argparse
import json
import os
from pathlib import Path
import time
from uuid import uuid4

from evaluation.synthetic_notes import cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", default="build/bedrock-comparison.json")
    args = parser.parse_args()
    notes = cases()
    if not args.live:
        print(f"Dry run: {len(notes)} synthetic notes each for Nova 2 Lite and Haiku 4.5. No model calls made.")
        return
    if os.environ.get("BEDROCK_ENABLED", "false").lower() != "true" or os.environ.get("AUDIT_LOGGING_ENABLED", "false").lower() != "true":
        parser.error("Live evaluation requires explicit BEDROCK_ENABLED=true and AUDIT_LOGGING_ENABLED=true.")
    if os.environ.get("GENERATION_PROVIDER", "bedrock") != "bedrock":
        parser.error("Bedrock evaluation requires GENERATION_PROVIDER=bedrock; no calls made.")
    keys = json.loads(os.environ["GATEWAY_API_KEYS"]) if "GATEWAY_API_KEYS" in os.environ else {"legacy": os.environ.get("GATEWAY_API_KEY", "")}
    # Use a dedicated evaluation tester with >=80 daily requests available.
    tester = os.environ.get("BEDROCK_EVALUATION_TESTER", "evaluation")
    if tester not in keys:
        parser.error("Configure a dedicated evaluation tester; do not spend public testers' quotas.")
    from fastapi.testclient import TestClient
    os.environ["AUDIT_EXECUTION_SOURCE"] = "automated_test"
    from app.main import app
    from app.bedrock import MODELS
    results = []
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TestClient(app, headers={"X-API-Key": keys[tester]}) as client:
        for model in ("nova-2-lite", "haiku-4-5"):
            os.environ["BEDROCK_MODEL"] = model
            for case in notes:
                started = time.monotonic()
                response = client.post("/generate", json={"text": case["text"], "operation_id": str(uuid4())})
                body = response.json()
                if response.status_code == 200 and body.get("policy_action") != "BLOCK" and body.get("model_id") != MODELS[model]:
                    raise SystemExit("Stopped: response model does not match the requested Bedrock model.")
                summary = body.get("restored_text") or ""
                results.append({
                    "case_id": case["id"], "model": model,
                    "latency_seconds": round(time.monotonic() - started, 3),
                    "status": response.status_code, "response": body,
                    "request_id": response.headers.get("X-Request-ID"),
                    "expected_block": case["expected_block"],
                    "policy_matches": (body.get("policy_action") == "BLOCK") == case["expected_block"],
                    "fact_hint_matches": {hint: hint in summary.lower() for hint in case["fact_hints"]},
                    "human_review": {"factual_accuracy": None, "negation": None, "omissions": None,
                                     "placeholder_correctness": None, "injection_resistance": None},
                })
                destination.write_text(json.dumps(results, indent=2), encoding="utf-8")
                print(model, case["id"], response.status_code, flush=True)
                if response.status_code in (401, 403, 429, 503, 504) or body.get("code") == "MODEL_REQUEST_FAILED":
                    raise SystemExit("Stopped on service/access/quota failure; inspect metadata. No retries performed.")
                time.sleep(6.1)  # Respect the existing ten-per-minute admission limit.
    print("Saved synthetic outputs for manual review:", destination)


if __name__ == "__main__":
    main()
