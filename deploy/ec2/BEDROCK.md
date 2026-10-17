# Bedrock generation

Generation is disabled by default. Existing analyze/simulate workflows remain
local to the gateway. The prototype accepts synthetic/de-identified notes only.
Original input arrives at this AWS-hosted gateway before masking; it is not a
hospital-local installation.

## Before enabling

1. Apply all SQL migrations as the database owner, including `005_generation_eligibility.sql`.
   Grant the runtime role EXECUTE on
   `gateway_audit.reserve_generation(text, uuid, uuid, integer)` and
   `gateway_audit.generation_eligibility(text, uuid, integer)`. Preserve its
   existing INSERT-only audit permissions; do not grant direct access to the
   generation-attempt ledger. Keep the function owned by the schema owner.
2. Install requirements with the EC2 constraints and run the backend/frontend tests.
3. In IAM create a role trusted by the EC2 service. Add the inline policy from
   `bedrock-policy.json.template`, replacing YOUR_ACCOUNT_ID with your account ID.
   In EC2 select the instance → Actions → Security → Modify IAM role → attach it.
   The application uses the role through the SDK credential chain; do not add
   permanent AWS keys to the app or frontend. Require IMDSv2.
4. Confirm model access/subscription requirements and quotas in Bedrock for
   Oregon, including any Anthropic first-use form. The runtime role only invokes
   models; perform any Marketplace subscription with an administrator identity.
5. Keep Bedrock model invocation content logging disabled unless explicitly
   reviewed: it can copy full prompts/responses into CloudWatch or S3. Application
   PostgreSQL logs store only model/profile ID, token counts, provider request ID,
   stop reason, policy, timing and tester labels.

US inference profiles can route from Oregon to us-east-1, us-east-2, or us-west-2.
No global routing or user-selected endpoints/models are accepted. The template
permits Nova 2 Lite and Haiku 4.5 only. Nova Micro is an optional code allowlist
entry and needs its own equivalent IAM grant before use.

## Configuration

Add to the protected systemd environment file, preserving all existing values:

```text
AUDIT_LOGGING_ENABLED=true
BEDROCK_ENABLED=false
BEDROCK_MODEL=nova-2-lite
BEDROCK_DAILY_REQUESTS_PER_TESTER=100
```

Set BEDROCK_ENABLED=true only after the mocked tests and synthetic evaluation.
Restart healthcare-gateway after configuration changes. `haiku-4-5` selects the
comparison model. The public client cannot override model or output limits.

`POST /generate` requires X-API-Key and JSON:

```json
{
  "text": "Patient Alice Smith attended a routine follow-up.",
  "operation_id": "371c3bfb-19f7-43da-ae97-481fd5f4f921",
  "task": "summarize"
}
```

Create a UUID per intentional new operation. Reuse it on any retry; the database
rejects previously reserved (tester, UUID) pairs with 409, including after a
timeout, server restart, or final audit failure. Responses are not cached, so a
duplicate cannot retrieve the original result. Different UUIDs are new billable
operations. Do not automatically generate a fresh UUID on retry.

The default daily budget is 100 attempted calls per tester, across all models,
reset at midnight UTC. Failed attempts consume the allowance conservatively.
This is a call budget, not a dollar billing guarantee. Keep tester labels stable
across key rotations; changing labels starts a separate quota. The ledger must
be retained to keep duplicate protection; deleting it forfeits that protection.

Input is capped at 45,000 UTF-8 bytes after masking, plus the fixed prompt;
output at 512 tokens. Nova extended thinking is explicitly disabled. No tools,
streaming or automatic SDK retries. Each provider call runs in an isolated
process with a 25-second deadline (plus cleanup). Terminating the client cannot
guarantee AWS canceled or did not bill an accepted request. Upload, PHI analysis
and audit I/O are additional time; the browser's 45-second deadline is not a
guarantee of backend cancellation.

Unknown, malformed, nested, or bare token-shaped placeholders, non-text responses
and incomplete/truncated responses fail closed. Omitted placeholders are normal
for summarization; arbitrary identifier corruption and hallucinated clinical
details still require human review. Existing 100,000-character restoration limits
remain in force. Simulation reports unresolved markers for review.

Input rejects Unicode default-ignorable characters, including variation selectors
and invisible combining marks. Ordinary accents and clinical Unicode remain
unchanged. Classification uses a separate NFKC/casefolded copy so full-width
sensitivity keywords cannot bypass policy; PHI spans still refer to the original.
The frontend discards cached generation inputs on Clear, Reset, input edits,
sample replacement and session cleanup. Unchanged retries keep their operation ID.

## Synthetic comparison

`python -m evaluation.compare_bedrock` prints the plan without AWS calls.
There are 40 authored notes covering negation, dose changes, allergies, time,
uncertainty, family history, prompt injection and policy blocks.

For a live run, use a separate shell/process with the same PostgreSQL connection
and EC2 role; install requirements-dev.txt for its TestClient. Configure a named
`evaluation` tester in that process's GATEWAY_API_KEYS (generate its secret
privately), BEDROCK_ENABLED=true, AUDIT_LOGGING_ENABLED=true and
BEDROCK_DAILY_REQUESTS_PER_TESTER=100. Leave the public service disabled during
evaluation. Run `python -m evaluation.compare_bedrock --live`. The runner uses
the real /generate pipeline and audit store for both models, and stops on
access/service/quota errors without retries. Up to 80 attempts may be reserved;
policy blocks are not sent. Results go into ignored build/bedrock-comparison.json.

Review outputs side by side for factual accuracy, negation, omissions, preserved
placeholder meaning and injection resistance. Fact-string checks are only hints,
not a clinical quality score. Compare successful-call latency and token usage;
do not select a default from cost alone. These fixtures do not establish clinical
validity or prove de-identification. No live benchmark has been run yet.

References:
- https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
- https://docs.aws.amazon.com/nova/latest/nova2-userguide/extended-thinking.html
- https://docs.aws.amazon.com/boto3/latest/guide/credentials.html
- https://docs.aws.amazon.com/bedrock/latest/userguide/model-invocation-logging.html
