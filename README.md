# Healthcare Privacy Gateway

Local prototype for synthetic or already de-identified clinical notes.

## Run

Configure PostgreSQL audit logging using the setup below before processing notes.
The application reads `DATABASE_URL` from the process environment. It does not
automatically load `.env`.

```powershell
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs. `/analyze` detects, masks, and classifies a note.
`/simulate` demonstrates restoration entirely locally; it does not call an LLM.

## Local round trip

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
No outbound cloud path is implemented yet. Both processing endpoints write
audit events to PostgreSQL.

Mappings are held only in the handler's local memory and cleared in `finally`,
including on failure or blocking. They are never returned or logged. Token
numbers can repeat across requests; restoration always uses the current
request's mapping. Clearing references is lifecycle cleanup, not secure memory
erasure. Restored responses contain the original synthetic identifiers and
are intended for the local caller only.

## Tests

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -B -m unittest discover -s tests -v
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

Use an existing local PostgreSQL database, or optionally start the included
Docker Compose database:

1. Copy `.env.example` to `.env` and replace the example password locally.
2. Run `docker compose up -d postgres`.
3. Set the connection string in the shell that will run the application:

```powershell
$env:DATABASE_URL = 'postgresql://gateway_owner:YOUR_PASSWORD@127.0.0.1:5432/gateway'
.venv/Scripts/python.exe -B -m app.audit --init-schema
```

Replace `YOUR_PASSWORD` locally and URL-encode special characters. Do not commit
credentials. For an existing database, substitute its connection details and
initialize with a schema-owner account. Docker initializes the schema on the
first creation of its data volume; the explicit command also supports existing
volumes. Data persists in the `audit_data` volume across container restarts.

Use a separate runtime role to prevent the application from changing audit rows.
For example, run these once as the database owner in `psql`, set its password
using `\password gateway_app`, and then use that role in `DATABASE_URL`:

```sql
CREATE ROLE gateway_app LOGIN;
GRANT CONNECT ON DATABASE gateway TO gateway_app;
GRANT USAGE ON SCHEMA gateway_audit TO gateway_app;
GRANT INSERT ON gateway_audit.events TO gateway_app;
GRANT USAGE ON SEQUENCE gateway_audit.events_id_seq TO gateway_app;
```

The runtime role needs no SELECT, UPDATE, DELETE, or schema-creation permission.
Use the owner or a separately authorized reader to inspect logs. This is an
append-only application path, not tamper-proof storage: database administrators
can still modify data. The sample Docker owner is for local setup, not runtime
access. Protect database backups and set a retention policy separately.

## What the audit records contain

`gateway_audit.events` stores a database timestamp, generated request UUID,
endpoint, event type, HTTP status, policy action, counts by retained entity type,
unresolved-token count, elapsed milliseconds, and a fixed error code. Counts are
detected occurrences after overlap removal, not unique token counts. Elapsed
time includes the initial audit write but excludes the final audit write.

No clinical text, masked text, original values, token mappings, unresolved-token
contents, caller headers, free-text project names, or exception messages are
stored. Caller authentication is not implemented yet, so these events do not
identify a verified researcher. Health checks, documentation, unmatched paths,
and unsupported HTTP methods are outside the processing-endpoint audit scope.

Each `/analyze` or `/simulate` request writes `started` before processing and
`completed` or `failed` afterward. Policy `BLOCK` is a completed decision, not a
server error. The response header `X-Request-ID` correlates both events.
Validation failures are logged with a generic 422 response that does not echo
the rejected input. Processing failures return a generic 500 response.

If audit storage is unavailable or unconfigured, the endpoint returns **503**.
Failure of the initial write prevents processing. Failure of the final write
suppresses the result; a previously committed start event remains for review.
A process crash or cancellation can also leave a start event without an outcome.
When the database cannot accept any writes, that failure cannot itself be
recorded there. `GET /` remains a liveness check, not database readiness.

Inspect recent metadata with an authorized database account:

```sql
SELECT occurred_at, request_id, endpoint, event_type, policy_action,
       entity_counts, status_code, duration_ms, error_code
FROM gateway_audit.events
ORDER BY occurred_at DESC
LIMIT 50;
```

Storage uses parameterized inserts and Psycopg connection contexts to commit
successful writes and close connections. See the
[Psycopg documentation](https://www.psycopg.org/psycopg3/docs/basic/usage.html).
