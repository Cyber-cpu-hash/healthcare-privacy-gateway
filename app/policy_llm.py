"""Local Policy LLM advisor (phase 1: Ollama on the same machine).

The advisor reads a clinical note and suggests ALLOW, MASK, or BLOCK.
Safety rules, in the order they are enforced:

1. Off by default. Nothing runs unless POLICY_LLM_ENABLED is set to 1/true/yes.
2. Local only. The Ollama address must be loopback (127.0.0.1, localhost, ::1).
   System proxy settings are ignored so the note can never be routed elsewhere.
3. Escalate only. The final action is the STRICTER of the rules action and the
   LLM suggestion. The LLM can never loosen what the rules decided.
4. Fail closed. When enabled, any error, timeout, or malformed reply means BLOCK.
5. No logging of note text or model output from this module.

Settings (environment variables):
    POLICY_LLM_ENABLED   1 / true / yes to turn the advisor on (default off)
    OLLAMA_URL           default http://127.0.0.1:11434
    POLICY_LLM_MODEL     default qwen3:8b
    POLICY_LLM_TIMEOUT   seconds, default 60 (the first call loads the model)
"""

import json
import os
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

ACTIONS = ("ALLOW", "MASK", "BLOCK")
_SEVERITY = {action: rank for rank, action in enumerate(ACTIONS)}
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3:8b"
DEFAULT_TIMEOUT = 60.0

BLOCK_CATEGORIES = (
    "MENTAL_HEALTH",
    "SUBSTANCE_USE",
    "HIV_STI",
    "REPRODUCTIVE_HEALTH",
    "GENETIC",
    "SEXUAL_OR_DOMESTIC_VIOLENCE",
    "MINOR_SENSITIVE_CARE",
)

SYSTEM_PROMPT = """You are the policy advisor inside a clinical privacy gateway.
You read one clinical note and decide how much of it may be sent to an external
cloud AI service. Judge the CONTENT of the note.

BLOCK categories (use these exact codes):
- MENTAL_HEALTH: depression, anxiety, panic attacks, bipolar, psychosis, suicidal
  ideation (SI), self-harm, psychiatric care, MDD, PTSD
- SUBSTANCE_USE: alcohol (EtOH), opioids, cocaine, any use disorder, detox,
  methadone or buprenorphine treatment
- HIV_STI: HIV, AIDS, PrEP or PEP, any sexually transmitted infection
- REPRODUCTIVE_HEALTH: pregnant, pregnancy, weeks gestation, prenatal or OB care,
  miscarriage, abortion, contraception, fertility or IVF treatment
- GENETIC: genetic test results or hereditary risk findings (for example BRCA)
- SEXUAL_OR_DOMESTIC_VIOLENCE: assault, abuse, intimate partner violence
- MINOR_SENSITIVE_CARE: any of the above for a patient under 18

What counts as an identifier (ONLY these): a person's name, a phone number, an
email, a street address, a medical record or account number, an SSN, or an exact
date such as a date of birth. The words "Pt" or "patient", ages, symptoms,
conditions, test results and pregnancy status are NOT identifiers.

Rules, in order:
1. If the note mentions any BLOCK category, the action is BLOCK. This includes
   past history, "in remission", "sober" or "in recovery", abbreviations and
   synonyms.
2. Do NOT count a condition the note explicitly says the patient does NOT have
   ("denies depression", "no history of HIV").
3. Otherwise MASK only if the note contains an identifier as defined above.
4. Otherwise ALLOW.

Examples:
- "Prenatal visit at 20 weeks; fetal heart rate normal." -> BLOCK, [REPRODUCTIVE_HEALTH]
- "Hx of opioid use disorder, stable on buprenorphine." -> BLOCK, [SUBSTANCE_USE]
- "Pt denies chest pain. Ankle X-ray negative." -> ALLOW, []
- "No history of HIV. Routine physical, labs normal." -> ALLOW, []
- "Seen by Dr. Patel for a cough; callback 555-0100." -> MASK, []

Reply with JSON only: {"action": "...", "categories": [...], "reason": "..."}.
"categories" lists the BLOCK category codes you found (empty if none). If
categories is not empty, action MUST be BLOCK. "reason" is one short sentence and
must NOT repeat any name, number, date, or other identifier from the note."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "categories": {"type": "array", "items": {"type": "string", "enum": list(BLOCK_CATEGORIES)}},
        "reason": {"type": "string"},
    },
    "required": ["action", "categories", "reason"],
}


class PolicyLLMError(Exception):
    """Any failure in the advisor. Messages never contain note text."""


@dataclass(frozen=True)
class Advice:
    action: str
    categories: list[str] = field(default_factory=list)
    reason: str = ""
    failed_closed: bool = False


@dataclass(frozen=True)
class Settings:
    enabled: bool
    url: str
    model: str
    timeout: float


def load_settings() -> Settings:
    enabled = os.environ.get("POLICY_LLM_ENABLED", "").strip().lower() in {"1", "true", "yes"}
    try:
        timeout = float(os.environ.get("POLICY_LLM_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    return Settings(
        enabled=enabled,
        url=os.environ.get("OLLAMA_URL", DEFAULT_URL).rstrip("/"),
        model=os.environ.get("POLICY_LLM_MODEL", DEFAULT_MODEL),
        timeout=timeout,
    )


def require_loopback(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in _LOOPBACK_HOSTS:
        raise PolicyLLMError("Policy LLM must run on this machine (loopback address only)")


def _post_json(url: str, body: dict, timeout: float) -> dict:
    """POST to the local model server with system proxies disabled."""
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        raise PolicyLLMError("Policy LLM request failed") from None


def parse_reply(content: str) -> Advice:
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        raise PolicyLLMError("Policy LLM reply was not JSON") from None
    if not isinstance(data, dict):
        raise PolicyLLMError("Policy LLM reply was not a JSON object")
    action = data.get("action")
    if action not in ACTIONS:
        raise PolicyLLMError("Policy LLM reply had no valid action")
    categories = data.get("categories") or []
    if not isinstance(categories, list) or not all(isinstance(c, str) for c in categories):
        raise PolicyLLMError("Policy LLM categories were malformed")
    reason = data.get("reason") or ""
    if not isinstance(reason, str):
        raise PolicyLLMError("Policy LLM reason was malformed")
    # Consistency guard: a model that names a sensitive category but picks a
    # softer action is overruled. Any category at all means BLOCK.
    if categories and action != "BLOCK":
        action = "BLOCK"
        reason = f"Escalated: sensitive category reported. {reason}"
    return Advice(action=action, categories=categories, reason=reason[:300])


def ask_llm(text: str, settings: Settings) -> Advice:
    require_loopback(settings.url)
    reply = _post_json(f"{settings.url}/api/chat", {
        "model": settings.model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "format": RESPONSE_SCHEMA,
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "seed": 0},
    }, settings.timeout)
    try:
        content = reply["message"]["content"]
    except (KeyError, TypeError):
        raise PolicyLLMError("Policy LLM reply was missing content") from None
    return parse_reply(content)


def get_advice(text: str, settings: Settings | None = None) -> Advice | None:
    """Return the LLM's advice, a fail-closed BLOCK on error, or None when disabled."""
    settings = settings or load_settings()
    if not settings.enabled:
        return None
    try:
        return ask_llm(text, settings)
    except PolicyLLMError:
        return Advice(action="BLOCK", reason="Policy LLM unavailable; failed closed", failed_closed=True)


def stricter(rules_action: str, advice: Advice | None) -> str:
    """The rules action is the floor. Advice can only raise it."""
    if advice is None:
        return rules_action
    return max(rules_action, advice.action, key=_SEVERITY.__getitem__)
