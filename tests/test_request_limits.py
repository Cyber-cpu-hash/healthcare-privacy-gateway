import asyncio
import json
import os
import queue
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from app.audit import DisabledAuditStore
from app.main import app
from app.request_limits import RequestLimiter, RequestLimitsMiddleware

KEY = "test-limits-" + "x" * 40


class RequestLimitTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"GATEWAY_API_KEY": KEY})
        env.start()
        self.addCleanup(env.stop)
        for name, replacement in [("audit_store", DisabledAuditStore()), ("request_limiter", RequestLimiter())]:
            original = getattr(app.state, name)
            setattr(app.state, name, replacement)
            self.addCleanup(setattr, app.state, name, original)
        self.client = TestClient(app, headers={"X-API-Key": KEY})
        self.addCleanup(self.client.close)

    def test_body_limit_boundary_before_detection(self):
        for endpoint in ("/analyze", "/simulate"):
            for size, expected in [(102400, 200), (102401, 413)]:
                body = b'{"text":"routine"}'
                body += b' ' * (size - len(body))
                with patch("app.main.detect_phi", return_value=[]) as detector:
                    response = self.client.post(endpoint, content=body, headers={"Content-Type": "application/json"})
                self.assertEqual(response.status_code, expected)
                self.assertEqual(detector.call_count, 1 if expected == 200 else 0)

    def test_ten_requests_shared_across_endpoints_then_retry_after(self):
        with patch("app.main.detect_phi", return_value=[]):
            for n in range(10):
                self.assertEqual(self.client.post("/analyze" if n % 2 else "/simulate", json={"text": "routine"}).status_code, 200)
            rejected = self.client.post("/simulate", json={"text": "routine"})
        self.assertEqual(rejected.status_code, 429)
        self.assertTrue(1 <= int(rejected.headers["Retry-After"]) <= 60)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_concurrent_processing_is_bounded_and_slots_are_reused(self):
        entered = queue.Queue()
        release = threading.Event()

        def slow_detect(text):
            entered.put(True)
            if not release.wait(10):
                raise RuntimeError("test synchronization timed out")
            return []

        with patch("app.main.detect_phi", side_effect=slow_detect):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.client.post, "/analyze", json={"text": "one"})
                second = pool.submit(self.client.post, "/simulate", json={"text": "two"})
                try:
                    entered.get(timeout=10)
                    entered.get(timeout=10)
                    rejected = self.client.post("/analyze", json={"text": "three"})
                    self.assertEqual(rejected.status_code, 503)
                    self.assertEqual(rejected.headers["Retry-After"], "1")
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=10).status_code, 200)
                self.assertEqual(second.result(timeout=10).status_code, 200)
            self.assertEqual(self.client.post("/simulate", json={"text": "four"}).status_code, 200)

    def test_failures_release_capacity(self):
        app.state.request_limiter = RequestLimiter(max_concurrent=1)
        with patch("app.main.detect_phi", side_effect=RuntimeError("test")):
            self.assertEqual(self.client.post("/analyze", json={"text": "routine"}).status_code, 500)
        self.assertEqual(self.client.post("/simulate", json={}).status_code, 422)
        with patch("app.main.detect_phi", return_value=[]):
            self.assertEqual(self.client.post("/analyze", json={"text": "routine"}).status_code, 200)

    def test_invalid_keys_do_not_consume_valid_key_quota(self):
        for _ in range(12):
            self.assertEqual(self.client.post("/analyze", json={}, headers={"X-API-Key": "wrong"}).status_code, 401)
        with patch("app.main.detect_phi", return_value=[]):
            self.assertEqual(self.client.post("/analyze", json={"text": "routine"}).status_code, 200)

    def test_window_expiry_key_isolation_and_key_redaction(self):
        now = [100.0]
        limiter = RequestLimiter(requests_per_minute=1, clock=lambda: now[0])
        self.assertIsNone(limiter.admit(KEY))
        limiter.release()
        self.assertEqual(limiter.admit(KEY), (429, 60))
        self.assertIsNone(limiter.admit("another-key"))
        limiter.release()
        self.assertNotIn(KEY, repr(limiter._requests))
        now[0] += 60
        self.assertIsNone(limiter.admit(KEY))
        limiter.release()

    def test_configuration_rejects_nonpositive_limits(self):
        for variable in ("MAX_REQUEST_BODY_BYTES", "API_RATE_LIMIT_PER_MINUTE", "MAX_CONCURRENT_REQUESTS", "REQUEST_BODY_TIMEOUT_SECONDS"):
            with patch.dict(os.environ, {variable: "0"}):
                with self.assertRaises(ValueError):
                    RequestLimiter.from_environment()


class StreamLimitTests(unittest.IsolatedAsyncioTestCase):
    async def run_request(self, messages, extra_headers=(), receive_override=None, fail_handler=False):
        limiter = RequestLimiter(max_body_bytes=10, body_timeout_seconds=0.02)
        scope = {
            "type": "http", "method": "POST", "path": "/analyze", "query_string": b"",
            "headers": [(b"x-api-key", KEY.encode()), (b"content-type", b"application/json"), *extra_headers],
            "app": SimpleNamespace(state=SimpleNamespace(request_limiter=limiter)),
        }
        sent = []
        bodies = []
        consumed = []

        async def receive():
            consumed.append(True)
            return messages.pop(0)

        async def handler(scope, receive, send):
            if fail_handler:
                raise RuntimeError("test")
            bodies.append((await receive())["body"])
            await JSONResponse({"ok": True})(scope, receive, send)

        async def send(message):
            sent.append(message)

        with patch.dict(os.environ, {"GATEWAY_API_KEY": KEY}):
            try:
                await RequestLimitsMiddleware(handler)(scope, receive_override or receive, send)
            finally:
                self.assertEqual(limiter._active, 0)
        return sent, bodies, consumed

    async def test_chunked_body_without_length_or_with_false_length_is_bounded(self):
        for headers in ([], [(b"content-length", b"1")]):
            sent, bodies, _ = await self.run_request([
                {"type": "http.request", "body": b"123456", "more_body": True},
                {"type": "http.request", "body": b"78901", "more_body": False},
            ], headers)
            self.assertEqual(sent[0]["status"], 413)
            self.assertEqual(bodies, [])

    async def test_exact_chunked_boundary_is_replayed(self):
        sent, bodies, _ = await self.run_request([
            {"type": "http.request", "body": b"12345", "more_body": True},
            {"type": "http.request", "body": b"67890", "more_body": False},
        ])
        self.assertEqual(sent[0]["status"], 200)
        self.assertEqual(bodies, [b"1234567890"])

    async def test_declared_size_rejected_without_reading(self):
        sent, _, consumed = await self.run_request([], [(b"content-length", b"11")])
        self.assertEqual(sent[0]["status"], 413)
        self.assertEqual(consumed, [])

    async def test_invalid_length_and_compression_rejected(self):
        for headers, expected in [([(b"content-length", b"-1")], 400), ([(b"content-encoding", b"gzip")], 415)]:
            sent, _, consumed = await self.run_request([], headers)
            self.assertEqual(sent[0]["status"], expected)
            self.assertEqual(consumed, [])

    async def test_disconnect_releases_slot(self):
        sent, bodies, _ = await self.run_request([{"type": "http.disconnect"}])
        self.assertEqual(sent, [])
        self.assertEqual(bodies, [])

    async def test_upload_timeout_releases_slot(self):
        async def stalled():
            await asyncio.sleep(10)

        sent, bodies, _ = await self.run_request([], receive_override=stalled)
        self.assertEqual(sent[0]["status"], 408)
        self.assertEqual(bodies, [])

    async def test_unexpected_handler_failure_releases_slot(self):
        with self.assertRaises(RuntimeError):
            await self.run_request([{"type": "http.request", "body": b""}], fail_handler=True)
