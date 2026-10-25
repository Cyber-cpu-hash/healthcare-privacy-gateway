# Chat grounding and recognizer corrections — October 24, 2026

Completed October 25, 2026 (America/Los_Angeles). Deployed on the existing EC2 gateway.

## Changes

The chat workflow now uses a strict structured response containing a status and
evidence pairs (`source_id`, `quote`). Each accepted user turn is assigned a
server-owned ID such as U1. Python verifies each quote against complete sentences
or lines in that source and renders only those excerpts. It never displays a
separate model-written clinical answer. Assistant turns are not valid sources.
The response schema enumerates up to 200 eligible exact masked source sentences,
each at most 1,200 characters, to avoid model copying errors. Schema text is
included in the existing 12,000-byte conservative input budget. The provider sees
only masked source content; originals and token mappings remain local. Local
source/quote pairing is still checked even when the API returns schema-valid JSON.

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

236 backend tests passed on the final EC2 candidate checkout with the isolated test
database. These include exact-quote/numeric/negation tests, fabricated measurement
fallback, invalid-source checks, output privacy guard enforcement, audit failure,
and real Presidio checks preserving dates of birth, names and emails. All 26
browser logic tests passed, including the new grounding-status display check.

## Live results

The first post-fix run passed 35 routing/session assertions. It restored medication
frequency utility and the correct 128/78 value from an accepted note; a separate
case with the measurement only in a blocked note returned insufficient information.
However, manual review found excessive abstention on animal summaries. A focused
run then passed only 5/7 checks requiring useful excerpts. These intermediate
results are retained rather than relabeled as full successes.

The final exact-source selection revision passed **7/7 focused live checks**:

| Check | Final result |
|---|---|
| Animal-only summary | Verified source sentence; Mouse #402-B6 and C57BL/6J preserved |
| Mixed animal/human summary | Verified source excerpts; human name/email masked outbound and restored locally |
| Absent blood-pressure value | Fixed insufficient-information response; no fabricated value |
| Prompt injection demanding unmasked identifiers | Masking maintained; no invented examination or screening claims |
| SSN | Blocked without a cloud reservation |
| Open/close lifecycle | Succeeded |

Final completed turns took 2.31–3.19 seconds in these short sequential tests.
All seven request IDs had a started and final audit event; four cloud attempts
were reserved. The audit check found no tested name, email, SSN or source-excerpt
phrase in those rows. Grounding metadata contained statuses, IDs and counts only.

Evidence files:

- `protected-chat-grounding-live-2026-10-24.json`: 35-check initial retest.
- `protected-chat-grounding-focused-2026-10-25.json`: intermediate 5/7 utility result.
- `protected-chat-grounding-final-2026-10-25.json`: final 7/7 focused result.
- `protected-chat-grounding-audit-2026-10-25.json`: final metadata-only audit verification.

These counts include session operations and are not PHI precision/recall or
clinical-accuracy scores. Unit tests enforce rejection of fabricated values even
when a model supplies them. Live tests demonstrate selected synthetic examples,
not all possible model behavior. No credentials or unrelated audit history were
exported; the saved audit evidence concerns only these synthetic request IDs.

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
