"""Security telemetry with an explicit allowlist: never serialize request content."""

import ipaddress
import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from time import monotonic
from uuid import uuid4

from starlette.responses import JSONResponse


logger = logging.getLogger("gateway.security")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    path = os.environ.get("SECURITY_LOG_FILE")
    handler = RotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8") if path else logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)


class SecurityEventsMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        state = scope.setdefault("state", {})
        request_id = str(uuid4())
        state["security_request_id"] = request_id
        started = monotonic()
        status = None
        endpoint = scope["path"].rstrip("/") or "/"
        if endpoint not in {"/", "/health", "/ready", "/audit/events", "/analyze", "/simulate", "/generate", "/auth/verify", "/docs", "/openapi.json", "/redoc", '/chat/open', '/chat/state', '/chat/turn', '/chat/close', '/chat/pdf-text'}:
            endpoint = "other"
        try:
            client_ip = str(ipaddress.ip_address((scope.get("client") or [None])[0]))
        except ValueError:
            client_ip = "unknown"

        async def observed_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = dict(message)
                message["headers"] = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                message["headers"].append((b"x-request-id", request_id.encode("ascii")))
            await send(message)

        try:
            await self.app(scope, receive, observed_send)
        except Exception:
            # Do not put exception messages or tracebacks containing clinical data in logs.
            state["security_failure"] = "processing_error"
            if status is None:
                await JSONResponse({"detail": "Request processing failed"}, status_code=500)(scope, receive, observed_send)
        finally:
            event = state.get("security_failure")
            if event is None and (status is None or status >= 400):
                event = {400: "invalid_request", 401: "authentication_failed", 403: "access_denied",
                         404: "not_found", 405: "method_not_allowed", 408: "upload_timeout",
                         413: "body_too_large", 415: "unsupported_encoding", 422: "validation_failed",
                         429: "rate_limited", 500: "processing_error", 503: "service_unavailable"}.get(status, "request_failed")
                if status is None:
                    event = "request_disconnected"
            if event is None and state.get("audit_action") == "BLOCK":
                event = "policy_blocked"
            if event:
                # Tester identity comes only from server configuration after successful auth.
                logger.info(json.dumps({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "component": "gateway", "event": event, "request_id": request_id,
                    "endpoint": endpoint, "status": status, "client_ip": client_ip,
                    "tester": state.get("security_tester"),
                    "duration_ms": max(0, round((monotonic() - started) * 1000)),
                }, separators=(",", ":")))
