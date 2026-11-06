# Healthcare Privacy Gateway

Local prototype for synthetic or already de-identified clinical notes.

The POC's `PHI_DETECTOR=local_llm` mode uses the **local LLM for PHI detection and
whole-note policy assessment**, with Presidio as reference-only comparison.
Presidio findings and comparison outages do not block cloud calls. SSN
blocking is enforced independently of LLM labels. Deterministic
Python code validates source spans, masks identifiers, and restores tokens locally.
Confidence is not measured accuracy. See [primary PHI detection](evaluation/LOCAL_LLM_PRIMARY_PHI.md)
for configuration, failure behavior, and POC limitations.
See [HCS/DS4P implementation](evaluation/HCS_DS4P_IMPLEMENTATION.md) for the draft
FHIR profile, supported labels, policy constraints, and validation status.

Open `/app/` on your gateway to use the research workspace. The UI supports PHI
analysis, local round-trip simulation, and optional cloud summaries with a tester API key. It is served by
FastAPI with no separate frontend server, build step, external assets, or analytics.
Keys and notes stay in page memory, never browser storage; leaving/reloading clears
them. End session or five minutes of inactivity clears the key, inputs, and results;
late responses cannot repopulate a cleared session. Browser cleanup does not revoke
the tester key or undo a request already received by the server. Revealed keys hide
after ten seconds or when the window loses focus. Notes and simulated responses
are capped at 20,000 Unicode characters; oversized pastes are rejected.
Run browser-logic regression tests with `node tests/frontend_security.test.cjs`.
All result strings are rendered as text, not HTML. A restrictive Content
Security Policy permits only same-origin assets and API calls. The root `/` serves the landing page; `/health` returns minimal liveness JSON; `/docs` remains the API documentation.

For AWS EC2 deployment, see [the Ubuntu EC2 setup](deploy/ec2/README.md).

Security events are logged separately from optional PostgreSQL auditing; see
[security-event logging](deploy/ec2/SECURITY-LOGGING.md) for events, privacy rules,
log locations, and rotation. API keys and clinical text are excluded.

## Run

Processing endpoints require `Content-Type: application/json` (an optional charset
parameter is accepted). Missing or other media types return 415. Unknown request
fields are rejected. Invalid field values return a generic 422 without echoing
input and produce a sanitized security event.

- `text`: strict string, 1–20,000 characters, not whitespace-only.
- `research_project`: optional/null, otherwise 1–64 ASCII letters, numbers,
  underscores or hyphens, e.g. `study-2026_01`. This is an identifier, not a free-text
  title or authorization decision; it is currently unused by processing.
- `simulated_response`: optional/null or a strict string up to 20,000 characters.
  Empty responses remain valid for simulation.

Text fields reject Unicode control characters (except tab, CR and LF), format
characters (including zero-width/bidirectional markers), and lone surrogates. Clinical Unicode, punctuation, and whitespace are preserved exactly;
no stripping or normalization changes PHI offsets. Code-like strings remain inert
data. These rules do not replace safe frontend rendering, parameterized SQL, or
future LLM prompt-injection defenses. The 100 KiB overall body limit still applies.

`/analyze`, `/simulate`, and `/generate` require an API key in the `X-API-Key` header.
Only one `X-API-Key` header is accepted, with a maximum value length of 128 UTF-8
bytes. Duplicate or oversized keys return a generic 401. Missing, malformed and
incorrect keys count toward a per-IP failure quota: the first 20 failures in a
60-second fixed window return 401; subsequent failures return 429 with
`Retry-After`. Set `AUTH_FAILURES_PER_MINUTE` to change this default. Valid keys
still work from that IP and retain their own processing quotas. Server-side auth
configuration errors return 503 without consuming failure quotas.

Failure counters reset on process restart, apply to all three processing endpoints,
and track at most 4,096 IPs per worker. When full, new invalid clients receive 429
until an entry expires. The app uses its ASGI client address; the EC2 Nginx proxy
overwrites forwarded headers, and Uvicorn trusts only loopback proxies. These
application controls do not prevent network-level denial-of-service attacks.

Set `GATEWAY_API_KEY` in the server environment to a random secret of at least
32 characters. Missing configuration returns 503; missing/incorrect client keys
return 401. Authentication is checked before request-body parsing and audit writes.
Rejected authentication attempts do not currently produce database audit records.
Health (`/`), Swagger (`/docs`), and the OpenAPI schema remain public.

A demo key generated for this working copy is stored in
`.secrets/gateway-api.env` (Git-ignored and excluded from deployment archives).
To load that key in PowerShell without displaying it:

```powershell
$env:GATEWAY_API_KEY = (Get-Content .secrets/gateway-api.env | Where-Object { $_.StartsWith('GATEWAY_API_KEY=') }).Substring(16)
```

For a fresh clone, generate a new key into the current process environment:

```powershell
$env:GATEWAY_API_KEY = .venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Start the application from that same terminal. In Swagger, click **Authorize**
and paste only the key value, then use **Try it out**. Other clients must send:

```text
X-API-Key: YOUR_KEY_VALUE
```

For separate tester keys, set `GATEWAY_API_KEYS` to a JSON object mapping tester
names to unique random secrets of at least 32 characters. This replaces the legacy
`GATEWAY_API_KEY` setting completely. Empty, malformed, short, or duplicate-key
configuration returns 503. Each key has its own 10-request/minute quota; the
two-request concurrency limit remains shared by all testers.

This deployment's three keys are stored locally in Git-ignored
`.secrets/tester-keys/tester-1.txt`, `tester-2.txt`, and `tester-3.txt`.
Give each tester only their own file privately. To load all keys for local testing:

```powershell
$env:GATEWAY_API_KEYS = Get-Content .secrets/tester-keys/keys.json -Raw
```

Remove a tester's entry or replace its secret and restart the service to revoke
that key without changing other testers' keys. Keys do not expire automatically
and are not user accounts. Do not embed them in a frontend build,
put it in a URL, or commit it. Use HTTPS for remote browser/API access or the
encrypted SSH tunnel for local testing. API-key support does not configure HTTPS.

The deployed EC2 instance now has **PostgreSQL audit logging enabled**; see
[database operation and querying](deploy/ec2/POSTGRESQL.md).
For local development, audit logging remains **disabled by default**. Both processing
endpoints run without a database and no audit records are saved in that mode.
`GET /health` returns `{"status":"running"}`. It is a liveness check, not a database-readiness check.
To enable PostgreSQL logging later, configure the database below, set
`AUDIT_LOGGING_ENABLED=true` in the process environment, and restart the app.
To explicitly disable it, set `AUDIT_LOGGING_ENABLED=false` and restart.
The application reads `DATABASE_URL` from the process environment. It does not
automatically load `.env`.

`PHI_DETECTOR` is required at startup. Set `local_llm` for the current workflow
(with the local model and review budgets configured), or explicitly select
`presidio` for legacy operation. Missing, empty, invalid or whitespace-padded
values stop startup; request processing and warmup also reject them.

```powershell
$env:PHI_DETECTOR = 'local_llm'
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs. `/analyze` detects, masks, and classifies a note.
`/simulate` demonstrates restoration entirely locally; it does not call an LLM.

## Local round trip

### Request limits

Both processing endpoints share these limits:

| Setting | Default | Rejection |
| --- | --- | --- |
| `MAX_REQUEST_BODY_BYTES` | 102400 bytes (100 KiB), entire JSON body | 413 |
| `API_RATE_LIMIT_PER_MINUTE` | 10 authenticated requests per key in a rolling 60 seconds | 429 |
| `MAX_CONCURRENT_REQUESTS` | 2 requests total, including upload and audit writes | 503 |
| `REQUEST_BODY_TIMEOUT_SECONDS` | 15 seconds for the entire body upload | 408 |

Configure positive integer values in the server environment and restart to apply.
Requests are rejected immediately when capacity is full; no processing queue is
created. Rate and capacity responses include `Retry-After` in seconds. The body
limit is enforced before JSON parsing, including chunked uploads without a
Content-Length header. Compressed bodies are not supported (415).

The rolling quota is shared across `/analyze` and `/simulate`. With the current
shared API key, all testers share that quota. Authenticated requests that reach
admission count even if later rejected for capacity, validation, or processing
errors. Invalid credentials and requests rejected by the initial size/header
checks do not consume the quota. `/`, `/docs`, and `/openapi.json` are unaffected.

Counters live in memory in **one server process** and reset on restart. Keep the
EC2 service at `--workers 1`; multiple workers or instances need coordinated
limits before these settings can be considered application-wide. Raw API keys
are not stored in limiter counters. Pre-processing rejections do not currently
write database audit events. The upload deadline is not a PHI-processing timeout.

These are demo limits, not protection against a network-level DDoS attack.

### Example

Send this JSON to `POST /simulate`:

```json
{
  "text": "Patient John Smith has a follow-up appointment. John Smith can be reached at 408-555-1234.",
  "simulated_response": "Contact [PERSON_001] at [PHONE_NUMBER_001] to confirm the follow-up appointment."
}
```

Tokens are assigned in order of first appearance. Repeated exact values of the
same entity type share a token within the request. Omit `simulated_response` to
use the masked note itself as the simulated response.

The result contains `masked_text`, `policy_action`, `simulated_response`,
`restored_text`, and `unresolved_tokens`. Unknown or altered bracketed markers
stay unchanged and are listed in `unresolved_tokens`; ordinary bracketed text
is also flagged conservatively. Unbracketed or malformed markers cannot reliably
be identified as tokens and remain unchanged.

`BLOCK` returns no simulated or restored response. `ALLOW` and `MASK` both use
the masked text for the default local echo (with no detections, it is unchanged).
The separate `/generate` endpoint provides an optional, disabled-by-default cloud generation path. When audit logging is enabled, both
processing endpoints write audit events to PostgreSQL.

Mappings are held only in the handler's local memory and cleared in `finally`,
including on failure or blocking. They are never returned or logged. Token
numbers can repeat across requests; restoration always uses the current
request's mapping. Clearing references is lifecycle cleanup, not secure memory
erasure. Restored responses contain the original synthetic identifiers and
are intended for the local caller only.

## Tests

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
$testPreviousDetector = $env:PHI_DETECTOR
try {
    # Baseline tests exercise legacy behavior; LLM/config tests override explicitly.
    $env:PHI_DETECTOR = 'presidio'
    .venv/Scripts/python.exe -B -m unittest discover -s tests -v
} finally {
    $env:PHI_DETECTOR = $testPreviousDetector
}
```

Tests use an in-memory audit stand-in. To also test actual PostgreSQL writes,
set `AUDIT_TEST_DATABASE_URL` to a **dedicated test database** with schema-owner
permissions; the integration test creates the audit schema and removes only
its own test event. Without it, that test is explicitly skipped.

## PostgreSQL audit setup

Install application dependencies:

```powershell
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

Use your existing PostgreSQL server. Choose the existing database where the
`gateway_audit` schema should live. Set the connection string in your shell or
IDE environment; `.env.example` is a reference and is not automatically loaded.
Initialize the schema once using an account with permission to create schemas
and tables in that database:

```powershell
$env:DATABASE_URL = 'postgresql://SCHEMA_OWNER:YOUR_PASSWORD@YOUR_DB_HOST:5432/YOUR_DATABASE'
.venv/Scripts/python.exe -B -m app.audit --init-schema
```

Replace the placeholders locally and URL-encode special characters in credentials.
Do not commit credentials. Initialization creates the audit schema, table, and
indexes inside the selected database; it does not create a database or modify
unrelated tables. For remote servers, use your administrator's TLS settings and
trusted CA certificate.

Use a separate runtime role to prevent the application from changing audit rows.
For example, run these once as the database owner in `psql`, set its password
using `\password gateway_app`, and then use that role in `DATABASE_URL`:

```sql
CREATE ROLE gateway_app LOGIN;
GRANT CONNECT ON DATABASE YOUR_DATABASE TO gateway_app;
GRANT USAGE ON SCHEMA gateway_audit TO gateway_app;
GRANT INSERT ON gateway_audit.events TO gateway_app;
GRANT USAGE ON SEQUENCE gateway_audit.events_id_seq TO gateway_app;
```

The runtime role needs no SELECT, UPDATE, DELETE, or schema-creation permission.
Use the owner or a separately authorized reader to inspect logs. This is an
append-only application path, not tamper-proof storage: database administrators
can still modify data. Protect database backups and set a retention policy
separately. Replace `YOUR_DATABASE` with your database name in the SQL above.
If you already have a suitable runtime role, grant permissions to that role
instead of creating another one.

Switch the application connection to the runtime role after initialization:

```powershell
$env:DATABASE_URL = 'postgresql://gateway_app:YOUR_PASSWORD@YOUR_DB_HOST:5432/YOUR_DATABASE'
$env:AUDIT_LOGGING_ENABLED = 'true'
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Future AWS database deployment

The audit writer uses standard PostgreSQL SQL and a configurable connection
string. If you choose Amazon RDS for PostgreSQL later, initialize the same schema
there, grant runtime permissions, and update the connection configuration.
Existing audit history needs a separate migration if you want to retain it in
the new database; changing the connection string does not transfer old rows.

An RDS connection can verify both the certificate chain and database hostname
using `sslmode=verify-full` and the AWS CA bundle:

```powershell
$env:DATABASE_URL = 'postgresql://gateway_app:YOUR_PASSWORD@YOUR_RDS_ENDPOINT:5432/YOUR_DATABASE?sslmode=verify-full'
$env:PGSSLROOTCERT = 'C:/path/to/global-bundle.pem'
```

Use the actual RDS endpoint and a locally installed current AWS CA bundle.
See [AWS PostgreSQL TLS documentation](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html).
Plan private network connectivity from the gateway and restrict database access
to the gateway's approved network path. Supply credentials through your chosen
deployment secret mechanism; automatic AWS secret retrieval and rotation are not
implemented here. No AWS resources have been provisioned or connected.

## What the audit records contain

### Demo audit viewer

Open **Audit activity** from the research workspace, or visit `/app/audit.html`.
The public demo feed shows the latest 100 events across all testers, newest first,
without an API key. Started and outcome records are separate events. Only timestamps,
request IDs, endpoints, event types, routing decisions, HTTP status, duration,
and request source are exposed. Tester identities, clinical text, token mappings,
model metadata, and credentials are excluded. Viewing does not create audit events.

`GET /audit/events` rejects query filters. Limits are 30 reads per rolling minute
per IP, 120 globally, and two concurrent reads. Counters are bounded, separate
from processing quotas, and in memory for the single-worker deployment; use shared
limiting before scaling to multiple workers. Restarting resets counters.
Processing and chat endpoints still require API keys.

The page refreshes every minute while visible. Manual refresh has a 30-second
cooldown and respects server Retry-After responses. UI and API responses use
`Cache-Control: no-store`. Database failures return 503 and leave previously
loaded rows visibly marked as stale.

Apply `sql/009_public_audit_feed.sql` as database owner, then grant the runtime role
only `EXECUTE ON FUNCTION gateway_audit.public_latest_events()`. Do not grant table
SELECT, UPDATE, or DELETE. The function uses a fixed search path, indexed ordering,
explicit columns, and a fixed 100-event limit.

### Stored fields

`gateway_audit.events` stores a database timestamp, generated request UUID,
endpoint, event type, HTTP status, policy action, counts by retained entity type,
unresolved-token count, elapsed milliseconds, and a fixed error code. Counts are
masked spans after overlap union, not unique token counts. Elapsed
time includes the initial audit write but excludes the final audit write.

No clinical text, masked text, original values, token mappings, unresolved-token
contents, caller headers, free-text project names, or exception messages are
stored. The `tester_id` column contains the server-configured key label (for example,
`tester-1`), not the key itself or proof of a person's identity. Health checks, documentation, unmatched paths,
and unsupported HTTP methods are outside the processing-endpoint audit scope.

When enabled, each `/analyze` or `/simulate` request writes `started` before processing and
`completed` or `failed` afterward. Policy `BLOCK` is a completed decision, not a
server error. The response header `X-Request-ID` correlates both events.
Validation failures are logged with a generic 422 response that does not echo
the rejected input. Processing failures return a generic 500 response.

When audit logging is enabled, unavailable or unconfigured storage returns **503**.
Disabled mode never connects to PostgreSQL, even if `DATABASE_URL` is set.
Failure of the initial write prevents processing. Failure of the final write
suppresses the result; a previously committed start event remains for review.
A process crash or cancellation can also leave a start event without an outcome.
When the database cannot accept any writes, that failure cannot itself be
recorded there. `GET /health` remains a liveness check, not database readiness.

Inspect recent metadata with an authorized database account:

```sql
SELECT occurred_at, tester_id, request_id, endpoint, event_type, policy_action,
       entity_counts, status_code, duration_ms, error_code
FROM gateway_audit.events
ORDER BY occurred_at DESC
LIMIT 50;
```

Storage uses parameterized inserts and Psycopg connection contexts to commit
successful writes and close connections. See the
[Psycopg documentation](https://www.psycopg.org/psycopg3/docs/basic/usage.html).

Restoration is limited to 100,000 Unicode characters per response. The gateway
counts the expanded size before substitution and rejects oversized output with
HTTP 422 and code `RESTORATION_LIMIT_EXCEEDED`; it does not truncate the result.
Rejections are audited as failed requests (`REQUEST_ERROR`) and recorded as
`restoration_limit_exceeded` security events without text or token mappings.
## Bedrock integration

The optional `/generate` endpoint summarizes masked notes using Bedrock, then
restores identifiers locally. It is disabled by default and requires PostgreSQL
auditing and durable attempt reservations. See [Bedrock setup and evaluation](deploy/ec2/BEDROCK.md)
before enabling it. A Cloud summary workflow is available in `/app/`.

## OpenAI integration

The same `/generate` endpoint also supports OpenAI with server-selected provider configuration. See [OpenAI setup](deploy/ec2/OPENAI.md). Both providers share privacy checks, audit requirements, daily quotas and duplicate prevention.

## Protected multi-turn chat

The separate `/app/chat.html` workspace supports temporary, text-only research
conversations. Each new turn and the assembled approved history pass through
local LLM detection and policy assessment, deterministic token masking, and
reference-only Presidio scans. Python maintains conversation-stable tokens
and restores replies locally. Cloud replies are checked before display or reuse.
Chat answers now consist of exact complete source excerpts from accepted user
turns. Python verifies the source ID and quote; invented facts, edited excerpts
and missing evidence produce an insufficient-information response. Assistant
history is not evidence. This verifies provenance, not clinical truth or relevance.
Blocked turns never enter approved history. Chat does not establish de-identification
or legal authorization; testing remains synthetic or already de-identified.

`POST /chat/open`, `/chat/state`, `/chat/turn` and `/chat/close` require a tester
API key. The server owns the history and checks conversation ownership, version
and operation ID. Clients cannot supply history, mappings or system instructions.
The existing summary workflow remains available.

Chats expire after 15 minutes without an accepted turn, or one hour total.
They are held only in the single gateway worker's memory and disappear on restart.
There is one active chat per tester, one in-flight turn per chat, 20 successful
turns maximum and at most 32 active chats globally. Each cloud request uses a
conservative 12,000-byte input/framing budget and 512 output tokens; cumulative
reserved processing units are capped at 60,000 per conversation. These bounds
can stop a conversation before 20 turns. Chat shares the existing per-tester
100/day local and 100/day cloud allowances and request-rate limits.

Only masked history is sent to OpenAI, with `store=false`, no provider conversation
ID, no tools, no automatic retries and no streaming. Provider retention settings
still apply; `store=false` is not a zero-retention guarantee. Audit records contain
metadata, not the transcript or token mapping. See [chat deployment and lifecycle](deploy/ec2/CHAT.md).

Protected Chat also supports an optional single-PDF text preview. The authenticated
`POST /chat/pdf-text` endpoint accepts raw PDF bytes (maximum 2 MiB / 20 pages),
extracts at most 18,000 characters in an isolated Linux process and returns text
for review before sending through the ordinary chat privacy checks. Received PDFs
are not saved to files. Active-content, encrypted and non-text PDFs are rejected;
extracted text remains untrusted. Uploads default to disabled until the sandbox,
memory-only proxy configuration and audit migration are verified on the server.
See [PDF security and deployment requirements](deploy/ec2/PDF.md).
