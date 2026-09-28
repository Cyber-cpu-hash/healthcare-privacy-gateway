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

## Local Policy LLM (optional, off by default)

`app/policy_llm.py` asks a local model (Ollama, default `qwen3:8b`) to suggest
ALLOW, MASK, or BLOCK for each note. The rules decision is the floor: the final
action is the stricter of the two, so the model can escalate but never loosen.
When enabled, any error, timeout, or malformed reply fails closed to BLOCK.
Only loopback addresses are accepted and system proxies are bypassed, so note
text never leaves the machine. Nothing from the model is logged.

Install [Ollama](https://ollama.com/download), then:

```powershell
ollama pull qwen3:8b
.venv/Scripts/python.exe -B scripts/try_policy_llm.py   # practice run, synthetic notes
$env:POLICY_LLM_ENABLED = '1'                            # turn it on for the gateway
```

Optional settings: `OLLAMA_URL` (default `http://127.0.0.1:11434`),
`POLICY_LLM_MODEL`, `POLICY_LLM_TIMEOUT` (seconds, default 60). `/analyze`
responses add `llm_action`, `llm_categories`, and `llm_reason` when enabled.
Unit tests mock the model and need no Ollama install.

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
