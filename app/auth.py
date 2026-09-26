"""Named tester API keys for the demo's processing endpoints."""

import json
import os
import secrets

from fastapi import HTTPException
from fastapi.security import APIKeyHeader


api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
MAX_API_KEY_BYTES = 128


def verify_api_key(supplied_key: str | None):
    if supplied_key is not None and len(supplied_key.encode("utf-8")) > MAX_API_KEY_BYTES:
        raise HTTPException(status_code=401, detail="Missing or invalid API key")
    try:
        if "GATEWAY_API_KEYS" in os.environ:
            keys = json.loads(os.environ["GATEWAY_API_KEYS"])
        else:
            keys = {"legacy": os.environ.get("GATEWAY_API_KEY", "")}
        if not isinstance(keys, dict) or not keys or any(
            not isinstance(name, str) or not name.strip()
            or not isinstance(key, str) or len(key) < 32 or len(key.encode("utf-8")) > MAX_API_KEY_BYTES
            for name, key in keys.items()
        ) or len(set(keys.values())) != len(keys):
            raise ValueError("Invalid key configuration")
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail="API authentication is not configured")
    matched_name = None
    for name, expected_key in keys.items():
        if secrets.compare_digest((supplied_key or "").encode("utf-8"), expected_key.encode("utf-8")):
            matched_name = name
    if matched_name is None:
        raise HTTPException(status_code=401, detail="Missing or invalid API key")
    return matched_name
