"""Audit processing endpoints, including validation errors, without reading bodies."""

from collections import Counter
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from app.audit import AuditEvent, AuditUnavailable, execution_source
from app.auth import verify_api_key
from app.bedrock import GenerationError
from app.masking import RestorationLimitExceeded
from app.policy_engine import PolicyUnavailable


def record_decision(request: Request | None, entities: list, action: str, decision=None):
    if request is not None:
        request.state.audit_counts = dict(Counter(e["entity_type"] for e in entities))
        request.state.audit_action = action
        if decision is not None:
            request.state.audit_policy = decision.model_dump()


def request_source(request):
    source = execution_source()
    if source != "live":
        return source
    # Informational client hint, never an authorization or quota decision.
    return "ui" if request.headers.getlist("X-Gateway-Client") == ["ui"] else "api"


class AuditedRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def audited(request: Request):
            request_id = UUID(request.state.security_request_id) if hasattr(request.state, "security_request_id") else uuid4()
            started = perf_counter()
            store = request.app.state.audit_store
            headers = {"X-Request-ID": str(request_id), "Cache-Control": "no-store"}
            request.state.audit_request_id = request_id
            source = request_source(request)
            # Authenticate before parsing clinical input or attempting DB writes.
            try:
                tester_id = verify_api_key(request.headers.get("X-API-Key"))
                request.state.audit_tester_id = tester_id
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=headers)
            try:
                await run_in_threadpool(store.write, AuditEvent(
                    request_id=request_id, endpoint=self.path, event_type="started",
                    tester_id=tester_id, request_source=source,
                ))
            except AuditUnavailable:
                request.state.security_failure = "audit_unavailable"
                return JSONResponse(
                    {"detail": "Audit database unavailable"}, status_code=503, headers=headers,
                )

            audit_succeeded = False
            response = None
            try:
                error_code = None
                try:
                    response = await handler(request)
                except PolicyUnavailable:
                    error_code = "POLICY_UNAVAILABLE"
                    request.state.security_failure = "policy_unavailable"
                    request.state.audit_action = "BLOCK"
                    response = JSONResponse({"detail": "Privacy policy unavailable", "code": error_code}, status_code=503)
                except GenerationError as exc:
                    error_code = "REQUEST_ERROR"
                    request.state.security_failure = exc.code.lower()
                    if exc.code.startswith('PHI_'):
                        request.state.audit_action = 'BLOCK'
                    response = JSONResponse({"detail": "PHI detection could not be completed" if exc.code.startswith('PHI_') else "Generation could not be completed", "code": exc.code}, status_code=exc.status)
                except RestorationLimitExceeded:
                    error_code = "REQUEST_ERROR"
                    request.state.security_failure = "restoration_limit_exceeded"
                    response = JSONResponse({
                        "detail": "Restored response exceeds the 100,000-character limit. Shorten the response or reduce repeated placeholders.",
                        "code": "RESTORATION_LIMIT_EXCEEDED",
                    }, status_code=422)
                except RequestValidationError:
                    # FastAPI's default validation detail can echo clinical input.
                    error_code = "VALIDATION_ERROR"
                    response = JSONResponse({"detail": "Invalid request body"}, status_code=422)
                except HTTPException as exc:
                    error_code = "REQUEST_ERROR"
                    response = JSONResponse({"detail": "Request failed"}, status_code=exc.status_code)
                except Exception:
                    request.state.security_failure = "processing_error"
                    error_code = "PROCESSING_ERROR"
                    response = JSONResponse({"detail": "Request processing failed"}, status_code=500)

                try:
                    await run_in_threadpool(store.write, AuditEvent(
                        request_id=request_id, endpoint=self.path,
                        event_type="failed" if response.status_code >= 400 else "completed",
                        status_code=response.status_code,
                        policy_action=getattr(request.state, "audit_action", None),
                        entity_counts=getattr(request.state, "audit_counts", {}),
                        unresolved_token_count=getattr(request.state, "audit_unresolved_count", 0),
                        duration_ms=max(0, round((perf_counter() - started) * 1000)),
                        error_code=error_code,
                        tester_id=tester_id,
                        model_metadata={**getattr(request.state, "model_metadata", {}),
                                        **({'chat': request.state.chat_metadata} if hasattr(request.state, 'chat_metadata') else {}),
                                        **({'phi_detection': request.state.phi_detection} if hasattr(request.state, 'phi_detection') else {}),
                                        **({'privacy_advisory': request.state.privacy_advisory} if hasattr(request.state, 'privacy_advisory') else {}),
                                        **({'policy': request.state.audit_policy} if hasattr(request.state, 'audit_policy') else {})},
                        request_source=source,
                    ))
                    audit_succeeded = True
                except AuditUnavailable:
                    request.state.security_failure = "audit_unavailable"
                    response = JSONResponse({"detail": "Audit database unavailable"}, status_code=503)
                response.headers.update(headers)
                return response

            finally:
                finalize = getattr(request.state, 'chat_finalize', None)
                if finalize is not None:
                    finalize(audit_succeeded and response is not None and response.status_code < 400)

        return audited
