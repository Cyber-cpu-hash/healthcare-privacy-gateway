import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app import contact, contact_limits
from app.request_limits import RequestLimiter, RequestLimitsMiddleware


class ContactTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.state.request_limiter = RequestLimiter()
        app.state.contact_limiter = RequestLimiter(max_body_bytes=8192, requests_per_minute=3)
        app.add_middleware(RequestLimitsMiddleware)
        app.include_router(contact.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.addCleanup(patch.stopall)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "quota.db"
        patch.dict(os.environ, CONTACT_TEAM_EMAIL="team@example.org", CONTACT_QUOTA_DB=str(self.path)).start()
        self.ses = patch.object(contact.boto3, "client").start().return_value
        self.reference = patch.object(contact, "detect_phi", return_value=[]).start()
        self.primary = patch.object(contact.llm_phi, "detect", return_value=([], {"assessment": {
            "action": "ALLOW", "uncertain": False, "sensitivity": [], "confidentiality": "N"}})).start()
        self.body = {"email": "visitor@example.org", "message": "Could we schedule a demo?"}

    def post(self, **changes):
        return self.client.post("/contact", json={**self.body, **changes})

    def test_team_only_and_length(self):
        self.assertEqual(self.post(confirmation="yes").status_code, 422)
        self.assertEqual(self.post(message="a"*251).status_code, 422)
        self.assertEqual(self.post(message="a"*250).json(), {"sent": True})
        self.ses.send_email.assert_called_once()
        self.assertEqual(self.ses.send_email.call_args.kwargs["Destination"]["ToAddresses"], ["team@example.org"])

    def test_requested_receipt_is_fixed_and_limited(self):
        self.assertEqual(self.post(confirmation=True).json()["confirmation"], "sent")
        receipt = self.ses.send_email.call_args.kwargs
        self.assertEqual(receipt["Destination"]["ToAddresses"], ["visitor@example.org"])
        self.assertNotIn(self.body["message"], str(receipt["Content"]))
        self.assertEqual(self.post(confirmation=True).json()["confirmation"], "sent")
        self.assertEqual(self.ses.send_email.call_count, 4)

    def test_failed_receipt_does_not_undo_inquiry(self):
        from botocore.exceptions import EndpointConnectionError
        self.ses.send_email.side_effect = [None, EndpointConnectionError(endpoint_url="test")]
        self.assertEqual(self.post(confirmation=True).json(), {"sent": True, "confirmation": "unconfirmed"})

    def test_topic_only_access_request_and_topic_validation(self):
        self.assertEqual(self.post(topic="Custom subject").status_code, 422)
        self.assertEqual(self.post(topic="Demo feedback", message="").status_code, 422)
        self.assertEqual(self.post(topic="Request a tester API key", message="").json(), {"sent": True})
        subject = self.ses.send_email.call_args.kwargs["Content"]["Simple"]["Subject"]["Data"]
        self.assertIn("Request a tester API key", subject)

    def test_access_topic_still_screens_supplied_message(self):
        self.assertEqual(self.post(topic="Request a tester API key", message="MRN 123456").status_code, 422)
        self.ses.send_email.assert_not_called()

    def test_same_source_changing_address_can_still_send_inquiry(self):
        self.assertEqual(self.post(confirmation=True).json()["confirmation"], "sent")
        result = self.post(email="another@example.org", confirmation=True)
        self.assertEqual(result.json(), {"sent": True, "confirmation": "sent"})
        self.assertEqual(self.ses.send_email.call_count, 4)

    def test_receipt_hourly_expiry_and_rolling_global_ceiling(self):
        with patch.object(contact_limits.time, "time", return_value=100000):
            for i in range(100):
                self.assertTrue(contact_limits.reserve_receipt(bytes([i // 10]), bytes([i % 10])))
            self.assertFalse(contact_limits.reserve_receipt(b"fresh", b"fresh"))
        with patch.object(contact_limits.time, "time", return_value=186400):
            for _ in range(10):
                self.assertTrue(contact_limits.reserve_receipt(b"same", b"source"))
            self.assertFalse(contact_limits.reserve_receipt(b"new", b"source"))
            self.assertFalse(contact_limits.reserve_receipt(b"same", b"other"))
        with patch.object(contact_limits.time, "time", return_value=190000):
            self.assertTrue(contact_limits.reserve_receipt(b"new", b"source"))
            self.assertFalse(contact_limits.reserve_receipt(b"same", b"other"))

    def test_existing_receipts_still_count_after_upgrade(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE receipts (email BLOB PRIMARY KEY, created INTEGER)")
            db.execute("CREATE TABLE receipt_sources (source BLOB PRIMARY KEY, created INTEGER)")
            db.execute("INSERT INTO receipts VALUES (?, ?)", (b"email", 100000))
            db.execute("INSERT INTO receipt_sources VALUES (?, ?)", (b"source", 100000))
        with patch.object(contact_limits.time, "time", return_value=100001):
            for _ in range(9):
                self.assertTrue(contact_limits.reserve_receipt(b"email", b"source"))
            self.assertFalse(contact_limits.reserve_receipt(b"new", b"source"))
            self.assertFalse(contact_limits.reserve_receipt(b"email", b"other"))

    def test_held_inquiry_never_triggers_requested_receipt(self):
        self.assertEqual(self.post(message="MRN 123456", confirmation=True).status_code, 422)
        self.ses.send_email.assert_not_called()

    def test_sensitive_or_unavailable_never_sends(self):
        self.assertEqual(self.post(message="Patient Sample, MRN 1234567").status_code, 422)
        self.reference.return_value = [{"entity_type": "PERSON"}]
        self.assertEqual(self.post().status_code, 422)
        self.primary.assert_not_called()
        self.reference.return_value = []
        self.primary.side_effect = RuntimeError("unavailable")
        self.assertEqual(self.post().status_code, 503)
        self.ses.send_email.assert_not_called()

    def test_policy_and_model_can_withhold(self):
        self.assertEqual(self.post(message="depression").status_code, 422)
        self.primary.return_value = ([], {"assessment": {"action": "BLOCK", "uncertain": True}})
        self.assertEqual(self.post().status_code, 422)
        self.ses.send_email.assert_not_called()

    def test_code_and_links_stop_before_screening(self):
        for message in ("&lt;script&gt;load()&lt;/script&gt;", "curl https://example.org", "SELECT * FROM patients"):
            response = self.post(message=message)
            self.assertEqual(response.status_code, 422)
            self.assertIn("describe the issue", response.json()["detail"])
        self.reference.assert_not_called()
        self.primary.assert_not_called()
        self.ses.send_email.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_technical_bug_report_remains_usable(self):
        self.assertEqual(self.post(message="The PDF upload returns error 422. Can you help?").status_code, 200)

    def test_atomic_rolling_quota_for_rotating_addresses(self):
        def attempt(i):
            try:
                contact_limits.reserve(f"visitor{i}@example.org", f"2001:db8::{i}")
                return 200
            except HTTPException as exc:
                return exc.status_code
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(12))), [200]*10 + [429]*2)
        with patch.object(contact_limits.time, "time", return_value=contact_limits.time.time()+86401):
            self.assertEqual(attempt(1), 200)
        self.assertNotIn(b"example.org", self.path.read_bytes())

    def test_distinct_sources_cannot_bypass_email_or_global_limit(self):
        for i in range(10):
            contact_limits.reserve("same@example.org", f"192.0.2.{i}")
        with self.assertRaises(HTTPException) as ctx:
            contact_limits.reserve("SAME@example.org", "192.0.2.4")
        self.assertEqual(ctx.exception.status_code, 429)
        for i in range(90):
            contact_limits.reserve(f"v{i}@example.org", f"198.51.100.{i}")
        with self.assertRaises(HTTPException) as ctx:
            contact_limits.reserve("new@example.org", "192.0.2.9")
        self.assertEqual(ctx.exception.status_code, 429)

    def test_unavailable_quota_store_holds_inquiry(self):
        with patch.dict(os.environ, CONTACT_QUOTA_DB=str(self.path.parent / "missing" / "db")):
            self.assertEqual(self.post().status_code, 503)
        self.primary.assert_not_called()
        self.ses.send_email.assert_not_called()
