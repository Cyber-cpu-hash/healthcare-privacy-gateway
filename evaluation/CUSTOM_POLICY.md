# Custom demo routing policy

The gateway loads `app/privacy_policy.json` for each processing request. Set the server-only `GATEWAY_POLICY_FILE` environment variable to use a different file. Deploy edits atomically, use a new version for each change, and run the synthetic tests before release. The API does not accept policy overrides, destination URLs or approval claims from note text or research_project.

## Rules and precedence

Each rule has an ID, description, action, match type and value. Pattern rules also have a category. Patterns run on NFKC/case-normalized text with punctuation, including underscores and other Unicode connector punctuation, converted to word separators. Original input and masking offsets are preserved. Negation and animal mentions do not override rules. Regular-expression matching has a per-rule timeout; configuration is limited to 32 rules and 64 KiB.

- `pattern` rules support `BLOCK` only, withholding the entire request from cloud generation. Section removal is not implemented.
- `entity_type` rules support `BLOCK` or `MASK` and match all source types retained during overlap resolution.
- `BLOCK` wins over `MASK`, independent of rule ordering.
- Identifiers always trigger `SYSTEM_MASK_IDENTIFIERS`, even if no configured rule matches. Configuration cannot allow unmasked detected identifiers.
- With no matches or identifiers, `SYSTEM_ALLOW_APPROVED` permits processing only in an approved workflow/destination context.
- An unapproved or missing context returns BLOCK with `SYSTEM_CONTEXT_DENIED`.
- Missing, malformed, oversized or invalid configuration, or a pattern timeout, returns HTTP 503 / POLICY_UNAVAILABLE; there is no fallback to permissive processing or cloud invocation.

The shipped demo approves analyze/local, simulate/local and generation through the existing fixed OpenAI and Bedrock adapters. Provider enablement, key authentication, quotas and audit requirements still apply. This list expresses demo operator approval, not institutional or legal authorization. The local LLM remains advisory.

Example additional rule:

```json
{
  "id": "BLOCK_PRIVATE_STUDY",
  "description": "Withhold mentions of the private study",
  "action": "BLOCK",
  "match": "pattern",
  "value": "\\bprivate study\\b",
  "category": "STUDY"
}
```

## Traceability

All successful processing responses contain `policy` with version, SHA-256 of the exact configuration, matched rule IDs, action, context and sensitivity categories. The UI displays the version, rules and action. PostgreSQL stores the same object in the existing `model_metadata.policy` JSONB field, alongside any provider/advisory metadata. No database migration is required. Rule matches store no clinical excerpts or matched values. Invalid policy failures record POLICY_UNAVAILABLE and BLOCK.

```sql
SELECT request_id, occurred_at, policy_action,
       model_metadata->'policy' AS policy
FROM gateway_audit.events
WHERE event_type = 'completed'
ORDER BY occurred_at DESC
LIMIT 50;
```

## Scope

These are conservative demo rules, not a validated HL7 profile, statutory decision engine or guarantee of de-identification. The legacy confidentiality display is explicitly marked as a demo classification; routing is evaluated independently. Keep a reviewed mapping of actual HL7 codes separate from these routing actions. Keyword gaps and false positives remain possible. Never use a text claim of consent, animal status or research approval as authorization.
