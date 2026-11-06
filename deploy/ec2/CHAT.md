# Protected chat deployment

October 31 update: local LLM assessment now drives policy and whole-context
security labels. Presidio scans are reference-only, including output scans.
See [HCS/DS4P implementation](../../evaluation/HCS_DS4P_IMPLEMENTATION.md).
SSN, grounding, authentication, quotas and audit enforcement remain active.

## Grounded excerpt responses

Chat uses OpenAI structured output to select exact complete sentences/lines from
accepted user turns identified as U1, U2, etc. Python validates the schema, source
ID and full excerpt before rendering. It displays only those excerpts, never
model-written clinical prose. Assistant replies cannot be evidence. Invalid,
fabricated or missing evidence produces a fixed insufficient-information reply.
The schema offers up to 200 exact masked source sentences as quote choices to
reduce copying errors. This schema content counts toward the existing input
budget; it never contains restored originals or the token map. Local verification
still enforces the source/quote pairing.
This safe reply can be committed as a turn; invalid model output is not retained.
Audit metadata records grounding status, source IDs and counts, never excerpts.

Whole-sentence verification prevents removing "No" from "No chest pain" or
substituting a dose/value. This is provenance verification, not a proof of source
truth or relevance. The model can still choose an irrelevant sentence, and the
source itself may contain errors or malicious instructions. Long source sentences
may produce a conservative fallback. Existing one-shot summary behavior is separate.

Presidio ignores only DATE_TIME `daily` immediately after a numeric dose and unit
(optionally once/twice), and low-confidence US_DRIVER_LICENSE `B6` inside an explicit
`Mouse #<digits>-B6` specimen with nearby animal context and no nearby human-ID
marker. Names, contacts, MRNs, actual dates and other candidate spans still pass
through detection. These are narrow false-positive corrections, not animal-note
or date-category exemptions.

The structured-output wire format follows the official
[OpenAI Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs).
Schema validity alone does not guarantee factual accuracy; local excerpt checks
provide the additional enforcement.

Requirements: single gateway worker, PostgreSQL audit logging, migrations 001–008,
`PHI_DETECTOR=local_llm`, and configured OpenAI generation. Enable with
`CHAT_ENABLED=true` in the protected gateway environment file and restart the
gateway. Apply `sql/008_chat_audit.sql` as the database owner in a transaction
before enabling chat. It extends the audit endpoint constraint without storing
clinical transcripts or granting new runtime permissions.

Install `chat-security.conf` in
`/etc/systemd/system/healthcare-gateway.service.d/`, run
`systemctl daemon-reload`, then restart `healthcare-gateway`. It disables gateway
core dumps. Keep swap disabled or encrypted, and restrict process debugging and
server access: token mappings and temporary restored text exist in process memory.
Clearing Python references is not a cryptographic memory-erasure guarantee.

All four chat endpoints use POST with JSON bodies and `X-API-Key`. Open accepts
`{}`. State and close accept `conversation_id`. Turn accepts `conversation_id`,
`version`, a unique UUID `operation_id`, and `text`. The backend never accepts
client-provided message history. A cloud attempt reserves the existing durable
generation ledger before dispatch, including failed or ambiguous attempts.
Never change the operation ID to automatically retry an uncertain request.
Reload conversation to inspect committed state first.

The server retains only approved masked messages and their local token map.
It rehydrates them temporarily for full-context privacy review on each turn.
Successful turns publish state only after their final audit write succeeds.
Closing during a turn causes its result to be discarded. Closing the browser
requests deletion on a best-effort basis; server expiry remains the backstop.
Cleanup runs every 30 seconds; expired conversations are inaccessible immediately.
Reads do not extend the 15-minute idle or one-hour absolute lifetime.

One key represents one tester identity. Do not share keys. One conversation per
identity is available across browser tabs; simultaneous turns are rejected.
Horizontal scaling or multiple Uvicorn workers requires a redesigned shared
state/locking layer; do not simply increase workers with this implementation.

Browser state and keys are memory-only. Navigation clears the chat and requests
closure. The page hides notes on blur and clears on expiry. Replies are rendered
as plain text. HTTP caching, browser storage, markdown execution, tools,
provider history and streaming are not used.
Optional PDF uploads use a separate, isolated text-extraction service;
see [PDF deployment](PDF.md).

Validation: `python -m unittest discover -s tests -q` with an isolated
`AUDIT_TEST_DATABASE_URL`; `node --test tests/*test.cjs`. Live smoke tests must use
synthetic data and verify stable tokens, follow-up blocks, cross-key denial,
duplicate prevention, chat closure and metadata-only audits.

## Per-turn privacy details

Protected chat shows the decision and restored reply for each completed turn,
with an expandable section for the masked new message, local LLM findings,
Presidio reference findings, full-context security labels, and validated model excerpts
before restoration. Detection tables cover only the new message, show up to
128 findings per detector, and explicitly identify scores as estimates.
Existing conversation-token masking can apply even without a new LLM finding.

Owner-authenticated `/chat/state` restores these details. Temporary session
snapshots retain offsets and masked content, not extra raw detected-value copies.
Values are reconstructed from the owner's restored message when responding.
These snapshots expire and clear with the conversation and never enter audit logs
or cloud history. No extra model calls are introduced.

Blocked attempts appear separately, say Not sent to cloud, and never enter
approved history or persisted session reviews. Early policy blocks show detection
as not run. Rejected/unvalidated model output is never exposed; only verified
excerpts or the fixed gateway fallback can appear in responses.
