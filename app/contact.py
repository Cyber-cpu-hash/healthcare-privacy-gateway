"""Public project inquiries. SES sends plain text to a server-configured inbox."""
import os
import re
import sqlite3
from html import unescape
from typing import Literal
from urllib.parse import unquote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app import llm_phi
from app.contact_limits import reserve, reserve_receipt
from app.input_guard import suspicious_instructions
from app.phi_detector import detect_phi
from app.policy_engine import contains_ssn, load_policy, matching_rules
from app.text_security import classification_text

router = APIRouter()
SENDER = "no-reply@clinical-privacy-gateway.com"
EMAIL = re.compile(r"[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}")


class Inquiry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=254)
    topic: Literal["Request a tester API key", "Technical issue", "Demo feedback", "General question"] = "General question"
    message: str = Field(max_length=250)
    confirmation: StrictBool = False


_CODE_OR_LINK = re.compile(
    r"```|~~~|</?[a-z][\w:-]*(?:\s[^>]*|/?)>|<!--|"
    r"\b(?:https?://|www\.|javascript:|data:text/)|"
    r"\$\(|\b(?:eval|exec|alert|print|system)\s*\(|"
    r"\b(?:curl|wget|sudo|powershell|bash|rm)\s+[-/\w]|"
    r"\b(?:select\s+.{1,100}?\s+from|(?:drop|alter|create)\s+table|insert\s+into)\b|"
    r"\b(?:def|function)\s+\w+\s*\(|\b(?:const|let|var)\s+\w+\s*=",
    re.DOTALL,
)


def contains_code_or_link(message):
    # Decode only for inspection. Send the original wording only after all checks pass.
    text = message
    for _ in range(2):
        text = unescape(unquote(text))
    return bool(_CODE_OR_LINK.search(classification_text(text)))


def sensitive_message(message):
    text = classification_text(message)
    if suspicious_instructions(text) or contains_ssn(text):
        return True
    # Contact messages leave as plain text, so any finding withholds the whole message.
    if re.search(r"\b(?:patient|mrn|dob|ssn|api[ _-]?key|bearer|password)\b|\bsk-[a-z0-9_-]{12,}", text):
        return True
    policy, _ = load_policy()
    if matching_rules(policy, message, []) or detect_phi(message):
        return True
    # The route has already reserved its own durable public screening quota.
    entities, metadata = llm_phi.detect(message, reserve=lambda: "reserved")
    assessment = metadata["assessment"]
    return bool(entities or assessment["action"] != "ALLOW" or assessment["uncertain"]
                or assessment["confidentiality"] != "N" or assessment["sensitivity"])


def send(client, recipient, subject, body):
    client.send_email(
        FromEmailAddress=SENDER,
        Destination={"ToAddresses": [recipient]},
        Content={"Simple": {"Subject": {"Data": subject}, "Body": {"Text": {"Data": body}}}},
    )


@router.post("/contact")
def contact(inquiry: Inquiry, request: Request):
    inbox = os.getenv("CONTACT_TEAM_EMAIL", "")
    if not EMAIL.fullmatch(inbox):
        raise HTTPException(503, "The contact form is currently unavailable.")
    if not EMAIL.fullmatch(inquiry.email) or len(inquiry.email.split("@")[0]) > 64:
        raise HTTPException(422, "Please enter a valid email address.")
    if not inquiry.message and inquiry.topic != "Request a tester API key":
        raise HTTPException(422, "Please enter a brief message.")
    try:
        if contains_code_or_link(inquiry.message):
            raise HTTPException(422, "Please describe the issue in words and remove code, commands, or links.")
    except ValueError:
        raise HTTPException(422, "Please use plain text without hidden characters.") from None
    email_id, source_id = reserve(inquiry.email, request.client.host if request.client else "unknown")
    try:
        sensitive = bool(inquiry.message) and sensitive_message(inquiry.message)
    except ValueError:
        raise HTTPException(422, "Please use plain text without hidden characters.") from None
    except Exception:
        raise HTTPException(503, "Privacy screening is unavailable. Please try again later.") from None
    if sensitive:
        raise HTTPException(422, "Please remove identifying or sensitive details and try again.")
    try:
        client = boto3.client("sesv2", region_name="us-west-2", config=Config(
            connect_timeout=4, read_timeout=6, retries={"total_max_attempts": 1}))
        send(client, inbox, f"Clinical Privacy Gateway: {inquiry.topic}",
             f"Topic: {inquiry.topic}\nContact email (provided by visitor): {inquiry.email}\n\n{inquiry.message}".rstrip())
    except (BotoCoreError, ClientError):
        raise HTTPException(503, "We could not confirm that your inquiry was sent.") from None

    if not inquiry.confirmation:
        return {"sent": True}
    try:
        if not reserve_receipt(email_id, source_id):
            return {"sent": True, "confirmation": "limited"}
        send(client, inquiry.email, "Clinical Privacy Gateway confirmation",
             "Thank you for contacting the Clinical Privacy Gateway team. We received your inquiry.")
    except (BotoCoreError, ClientError, sqlite3.Error):
        request.state.security_failure = "contact_confirmation_unavailable"
        return {"sent": True, "confirmation": "unconfirmed"}
    return {"sent": True, "confirmation": "sent"}
