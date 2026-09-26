"""Bounded request admission for the single-worker demo deployment."""

import hashlib
import math
import os
import threading
from collections import deque
from time import monotonic
from uuid import uuid4

import anyio
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.auth import verify_api_key


def positive_integer(name, default):
    value = int(os.environ.get(name, default))
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


class RequestLimiter:
    """Shared by both endpoints; counters belong to one server process."""

    def __init__(self, max_body_bytes=102400, requests_per_minute=10,
                 max_concurrent=2, body_timeout_seconds=15, clock=monotonic):
        self.max_body_bytes = max_body_bytes
        self.requests_per_minute = requests_per_minute
        self.max_concurrent = max_concurrent
        self.body_timeout_seconds = body_timeout_seconds
        self.clock = clock
        self._lock = threading.Lock()
        self._requests = {}
        self._active = 0

    @classmethod
    def from_environment(cls):
        return cls(
            max_body_bytes=positive_integer("MAX_REQUEST_BODY_BYTES", 102400),
            requests_per_minute=positive_integer("API_RATE_LIMIT_PER_MINUTE", 10),
            max_concurrent=positive_integer("MAX_CONCURRENT_REQUESTS", 2),
            body_timeout_seconds=positive_integer("REQUEST_BODY_TIMEOUT_SECONDS", 15),
        )

    def admit(self, api_key):
        key_id = hashlib.sha256(api_key.encode("utf-8")).digest()
        with self._lock:
            now = self.clock()
            # Expire idle keys as well as old requests; never store raw secrets.
            for key in list(self._requests):
                history = self._requests[key]
                while history and history[0] <= now - 60:
                    history.popleft()
                if not history:
                    del self._requests[key]
            history = self._requests.setdefault(key_id, deque())
            if len(history) >= self.requests_per_minute:
                return 429, max(1, math.ceil(60 - (now - history[0])))
            history.append(now)
            if self._active >= self.max_concurrent:
                return 503, 1
            self._active += 1
            return None

    def release(self):
        with self._lock:
            self._active -= 1


class RequestLimitsMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") not in {"/analyze", "/simulate"}:
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        limiter = scope["app"].state.request_limiter

        async def reject(status, detail, retry_after=None):
            headers = {"X-Request-ID": str(uuid4())}
            if retry_after is not None:
                headers["Retry-After"] = str(retry_after)
            await JSONResponse({"detail": detail}, status_code=status, headers=headers)(scope, receive, send)

        api_key = request.headers.get("X-API-Key")
        try:
            request.state.security_tester = verify_api_key(api_key)
        except HTTPException as exc:
            request.state.security_failure = "authentication_failed" if exc.status_code == 401 else "authentication_unconfigured"
            await reject(exc.status_code, exc.detail)
            return

        if request.headers.get("Content-Encoding", "identity").lower() != "identity":
            await reject(415, "Compressed request bodies are not supported")
            return
        lengths = request.headers.getlist("Content-Length")
        if lengths:
            if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > 20:
                await reject(400, "Invalid Content-Length")
                return
            if int(lengths[0]) > limiter.max_body_bytes:
                await reject(413, "Request body exceeds size limit")
                return

        denial = limiter.admit(api_key)
        if denial:
            status, retry_after = denial
            request.state.security_failure = "rate_limited" if status == 429 else "capacity_exceeded"
            await reject(status, "Rate limit exceeded" if status == 429 else "Processing capacity is full", retry_after)
            return

        try:
            body = bytearray()
            try:
                # One total upload deadline, not a deadline reset for every chunk.
                with anyio.fail_after(limiter.body_timeout_seconds):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        chunk = message.get("body", b"")
                        if len(body) + len(chunk) > limiter.max_body_bytes:
                            await reject(413, "Request body exceeds size limit")
                            return
                        body.extend(chunk)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                await reject(408, "Request body upload timed out")
                return

            delivered = False

            async def bounded_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, bounded_receive, send)
        finally:
            # Also release on validation errors, audit failures, or disconnects.
            limiter.release()
