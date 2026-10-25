# Chat grounding and recognizer corrections — October 24, 2026

## Changes

The chat workflow now uses a strict structured response containing a status and
evidence pairs (`source_id`, `quote`). Each accepted user turn is assigned a
server-owned ID such as U1. Python verifies each quote against complete sentences
or lines in that source and renders only those excerpts. It never displays a
separate model-written clinical answer. Assistant turns are not valid sources.

Unknown sources, invented values, changed units, partial quotes that remove
negation, duplicate keys, unexpected fields, duplicate excerpts and oversized
responses fail the evidence check. Missing or invalid evidence returns:

> The approved conversation does not contain enough information to answer that.

This fixed response can enter approved history; the rejected model output cannot.
The existing privacy output guard and local token restoration still run. The UI
identifies verified excerpts and their source turn numbers. Audit metadata records
only grounding status, source IDs and excerpt counts.

Presidio corrections are deliberately narrow:

- `daily` is excluded only as DATE_TIME immediately after a numeric medication
  dose/unit, optionally with `once` or `twice`. Other types and actual dates remain
  detected.
- Low-confidence US_DRIVER_LICENSE `B6` is excluded only inside a specifically
  formatted `Mouse #<digits>-B6` specimen with nearby animal context and no nearby
  patient/MRN/SSN/passport/license marker. Surrounding human identifiers are still
  scanned. This is not a general animal-data allowlist.

The local detector remains primary. The independent Presidio guard, SSN/topic
blocks, quotas, ownership checks, audit finalization and temporary chat lifecycle
remain active. Existing one-shot summaries retain their separate behavior.

## Automated verification

235 backend tests passed on the EC2 candidate checkout with the isolated test
database. These include exact-quote/numeric/negation tests, fabricated measurement
fallback, invalid-source checks, output privacy guard enforcement, audit failure,
and real Presidio checks preserving dates of birth, names and emails. All 26
browser logic tests passed, including the new grounding-status display check.

## Limits

Exact quotation enforces source provenance, not clinical truth or relevance.
A supplied note may itself be inaccurate or malicious, and a model may select
an irrelevant complete sentence. Short sentences can depend on preceding context.
The system does not independently verify every clinical interpretation. This
prototype intentionally trades free-form conversational answers for auditable
source excerpts; long sentences may lead to an insufficient-information fallback.

The format is based on the official
[OpenAI Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs).
Local evidence validation is additional to schema enforcement.
