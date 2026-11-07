"""Bounded request admission for the single-worker demo deployment."""

import hashlib
import math
import os
import threading
from collections import OrderedDict, deque
from time import monotonic
from uuid import uuid4

import anyio
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.auth import verify_api_key
from app.pdf_worker import MAX_BYTES as MAX_PDF_BYTES, DOCX_MIME


def positive_integer(name, default):
    value = int(os.environ.get(name, default))
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


class RequestLimiter:
    """Shared by both endpoints; counters belong to one server process."""

    def __init__(self, max_body_bytes=102400, requests_per_minute=10,
                 max_concurrent=2, body_timeout_seconds=15, clock=monotonic,
                 auth_failures_per_minute=20, max_auth_clients=4096, max_clients=4096):
        self.max_body_bytes = max_body_bytes
        self.requests_per_minute = requests_per_minute
        self.max_concurrent = max_concurrent
        self.body_timeout_seconds = body_timeout_seconds
        self.clock = clock
        self._lock = threading.Lock()
        self._requests = {}
        self.max_clients = max_clients
        self._active = 0
        self.auth_failures_per_minute = auth_failures_per_minute
        self.max_auth_clients = max_auth_clients
        self._auth_failures = OrderedDict()

    @classmethod
    def from_environment(cls):
        return cls(
            max_body_bytes=positive_integer("MAX_REQUEST_BODY_BYTES", 102400),
            requests_per_minute=positive_integer("API_RATE_LIMIT_PER_MINUTE", 10),
            max_concurrent=positive_integer("MAX_CONCURRENT_REQUESTS", 2),
            body_timeout_seconds=positive_integer("REQUEST_BODY_TIMEOUT_SECONDS", 15),
            auth_failures_per_minute=positive_integer("AUTH_FAILURES_PER_MINUTE", 20),
        )

    def record_auth_failure(self, client):
        """Bounded per-IP fixed windows; successful keys are never blocked here."""
        with self._lock:
            now = self.clock()
            while self._auth_failures:
                first = next(iter(self._auth_failures))
                if self._auth_failures[first][0] > now:
                    break
                self._auth_failures.popitem(last=False)
            if client not in self._auth_failures:
                if len(self._auth_failures) >= self.max_auth_clients:
                    # Fail closed for new invalid clients rather than evict active windows.
                    return max(1, math.ceil(next(iter(self._auth_failures.values()))[0] - now))
                self._auth_failures[client] = [now + 60, 0]
            window = self._auth_failures[client]
            if window[1] >= self.auth_failures_per_minute:
                return max(1, math.ceil(window[0] - now))
            window[1] += 1
            return None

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
            if key_id not in self._requests and len(self._requests) >= self.max_clients:
                return 503, 60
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
        audit_read = scope['type'] == 'http' and scope['method'] == 'GET' and scope['path'].rstrip('/') == '/audit/events'
        pdf_upload = scope['type'] == 'http' and scope['method'] == 'POST' and scope['path'].rstrip('/') == '/chat/pdf-text'
        contact = scope['type'] == 'http' and scope['method'] == 'POST' and scope['path'].rstrip('/') == '/contact'
        if not contact and not audit_read and (scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") not in {"/analyze", "/simulate", "/generate", "/auth/verify", '/chat/open', '/chat/state', '/chat/turn', '/chat/close', '/chat/pdf-text'}):
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        limiter = scope["app"].state.request_limiter
        if contact:
            limiter = scope['app'].state.contact_limiter
        body_limit = MAX_PDF_BYTES if pdf_upload else limiter.max_body_bytes

        async def reject(status, detail, retry_after=None):
            headers = {"X-Request-ID": str(uuid4()), 'Cache-Control': 'no-store'}
            if retry_after is not None:
                headers["Retry-After"] = str(retry_after)
            await JSONResponse({"detail": detail}, status_code=status, headers=headers)(scope, receive, send)

        if audit_read:
            # ASGI peer identity only; Uvicorn trusts forwarded addresses solely
            # from the configured Nginx proxy, which overwrites client headers.
            client = request.client.host if request.client else 'unknown'
            public_limiter = scope['app'].state.audit_read_limiter
            global_limiter = scope['app'].state.audit_global_limiter
            denial = public_limiter.admit(client)
            if denial:
                status, retry_after = denial
                await reject(status, 'Audit refresh limit reached. Please try again later.', retry_after)
                return
            try:
                denial = global_limiter.admit('public-audit')
                if denial:
                    status, retry_after = denial
                    await reject(status, 'Audit feed is busy. Please try again later.', retry_after)
                    return
                try:
                    await self.app(scope, receive, send)
                finally:
                    global_limiter.release()
            finally:
                public_limiter.release()
            return

        if contact:
            client_key = request.client.host if request.client else 'unknown'
        else:
            api_keys = request.headers.getlist("X-API-Key")
            client_key = api_keys[0] if len(api_keys) == 1 else None
            try:
                if len(api_keys) > 1:
                    raise HTTPException(status_code=401, detail="Missing or invalid API key")
                request.state.security_tester = verify_api_key(client_key)
            except HTTPException as exc:
                request.state.security_failure = "authentication_failed" if exc.status_code == 401 else "authentication_unconfigured"
                if exc.status_code == 401:
                    # Use the ASGI peer identity; never trust arbitrary forwarded headers here.
                    client = request.client.host if request.client else "unknown"
                    retry_after = limiter.record_auth_failure(client)
                    if retry_after is not None:
                        request.state.security_failure = "authentication_rate_limited"
                        await reject(429, "Too many failed authentication attempts", retry_after)
                        return
                await reject(exc.status_code, exc.detail)
                return

        if request.headers.get("Content-Encoding", "identity").lower() != "identity":
            await reject(415, "Compressed request bodies are not supported")
            return
        if pdf_upload and os.environ.get('PDF_UPLOAD_ENABLED') != 'true':
            await reject(503, 'PDF uploads are unavailable')
            return
        content_types = request.headers.getlist("Content-Type")
        allowed_types = ('application/pdf', DOCX_MIME) if pdf_upload else ('application/json',)
        if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() not in allowed_types:
            request.state.security_failure = "unsupported_media_type"
            await reject(415, 'Content-Type must be ' + ' or '.join(allowed_types))
            return
        lengths = request.headers.getlist("Content-Length")
        if lengths:
            if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > 20:
                await reject(400, "Invalid Content-Length")
                return
            if int(lengths[0]) > body_limit:
                await reject(413, "Request body exceeds size limit")
                return

        denial = limiter.admit(client_key)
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
                        if len(body) + len(chunk) > body_limit:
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
            body.clear()
            limiter.release()
