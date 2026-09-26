"""Shared API key authentication for the demo's processing endpoints."""

import os
import secrets

from fastapi import HTTPException
from fastapi.security import APIKeyHeader


api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(supplied_key: str | None):
    expected_key = os.environ.get("GATEWAY_API_KEY", "")
    if len(expected_key) < 32:
        raise HTTPException(status_code=503, detail="API authentication is not configured")
    if supplied_key is None or not secrets.compare_digest(
        supplied_key.encode("utf-8"), expected_key.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Missing or invalid API key")
