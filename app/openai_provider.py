"""Bounded, text-only OpenAI Responses transport; accepts masked notes only."""

import http.client
import json
import os
import re
import ssl
from dataclasses import dataclass

from app.bedrock import (
    GenerationError, MAX_INPUT_BYTES, MAX_OUTPUT_TOKENS,
    MAX_RESPONSE_CHARACTERS, SYSTEM_PROMPT, run_worker,
)

MODEL = "gpt-4.1-mini-2025-04-14"
MAX_WIRE_BYTES = 262144


@dataclass(frozen=True)
class OpenAISettings:
    model_id: str = MODEL
    daily_requests: int = 100

    @classmethod
    def from_environment(cls):
        enabled = os.environ.get("OPENAI_ENABLED", "false").strip().lower()
        if enabled == "false":
            raise GenerationError("GENERATION_DISABLED")
        try:
            daily = int(os.environ.get("OPENAI_DAILY_REQUESTS_PER_TESTER", "100"))
            if (enabled != "true" or not 1 <= daily <= 1000
                    or os.environ.get("OPENAI_MODEL", MODEL) != MODEL):
                raise ValueError()
            api_key()
        except ValueError:
            raise GenerationError("GENERATION_CONFIGURATION_ERROR") from None
        return cls(MODEL, daily)


def api_key():
    key = os.environ.get("OPENAI_API_KEY", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,512}", key):
        raise ValueError("Invalid credential configuration")
    return key


def responses_payload(masked_text, model_id):
    if model_id != MODEL:
        raise GenerationError("GENERATION_CONFIGURATION_ERROR")
    if len(masked_text.encode("utf-8")) > MAX_INPUT_BYTES:
        raise GenerationError("MODEL_INPUT_TOO_LARGE", 422)
    return {"model": model_id, "instructions": SYSTEM_PROMPT,
            "input": [{"role": "user", "content": masked_text}],
            "max_output_tokens": MAX_OUTPUT_TOKENS, "temperature": 0,
            "store": False, "background": False, "stream": False,
            "tools": [], "tool_choice": "none"}


def parse_response(response, request_id):
    if not isinstance(response, dict):
        raise GenerationError("MODEL_INVALID_RESPONSE", 502)
    usage = response.get("usage")
    if not isinstance(usage, dict) or not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id):
        raise GenerationError("MODEL_INVALID_RESPONSE", 502)
    metadata = {"model_id": MODEL, "provider_request_id": request_id,
                "stop_reason": "completed"}
    for name in ("input_tokens", "output_tokens"):
        value = usage.get(name)
        if type(value) is not int or not 0 <= value <= 1_000_000:
            raise GenerationError("MODEL_INVALID_RESPONSE", 502)
        metadata[name] = value
    if response.get("status") != "completed":
        metadata["stop_reason"] = "incomplete"
        return {"error": "MODEL_INCOMPLETE_RESPONSE", "metadata": metadata}
    output = response.get("output")
    parts = []
    if not isinstance(output, list) or not output:
        raise GenerationError("MODEL_INVALID_RESPONSE", 502)
    for message in output:
        if (not isinstance(message, dict) or message.get("type") != "message"
                or message.get("role") != "assistant" or message.get("status") != "completed"
                or not isinstance(message.get("content"), list) or not message["content"]):
            return {"error": "MODEL_INVALID_RESPONSE", "metadata": metadata}
        for block in message["content"]:
            if not isinstance(block, dict) or block.get("type") != "output_text" or not isinstance(block.get("text"), str):
                return {"error": "MODEL_INVALID_RESPONSE", "metadata": metadata}
            parts.append(block["text"])
    if sum(map(len, parts)) > MAX_RESPONSE_CHARACTERS or not "".join(parts).strip():
        return {"error": "MODEL_INVALID_RESPONSE", "metadata": metadata}
    return {"text": "".join(parts), "metadata": metadata}


def _worker(connection, payload):
    client = None
    try:
        # Fixed destination, verified TLS, no proxies, redirects or automatic retries.
        client = http.client.HTTPSConnection("api.openai.com", timeout=20,
                                            context=ssl.create_default_context())
        client.request("POST", "/v1/responses", body=json.dumps(payload).encode("utf-8"),
                       headers={"Authorization": "Bearer " + api_key(),
                                "Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            connection.send({"error": "MODEL_REQUEST_FAILED", "metadata": {}})
            return
        body = response.read(MAX_WIRE_BYTES + 1)
        if len(body) > MAX_WIRE_BYTES:
            raise GenerationError("MODEL_INVALID_RESPONSE", 502)
        connection.send(parse_response(json.loads(body), response.getheader("x-request-id")))
    except GenerationError as error:
        connection.send({"error": error.code, "metadata": {}})
    except Exception:
        # Neither upstream error bodies nor credentials enter responses or logs.
        connection.send({"error": "MODEL_REQUEST_FAILED", "metadata": {}})
    finally:
        if client is not None:
            client.close()
        connection.close()


def generate(masked_text, settings):
    return run_worker(responses_payload(masked_text, settings.model_id), _worker)
