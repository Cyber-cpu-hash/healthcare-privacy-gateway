# Whole-note HCS/DS4P implementation — October 31, 2026

## Scope and status

This is a project-specific synthetic-data POC, not a certified HL7 implementation
or a determination that cloud disclosure is legally authorized. FHIR R4 4.0.1 and
FHIR DS4P STU1 1.0.0 are the pinned structural baselines. `fhir/` contains a draft
Basic resource profile, local code systems/value sets, package manifest and a
synthetic example. Canonical URLs identify these draft artifacts; they are not
currently published FHIR server endpoints. The resource is a metadata-only
assessment of the corresponding request, not an imported EHR document.

The runtime validates model output using strict Pydantic schemas and constructs
FHIR metadata itself. Artifact consistency checks run in the unit suite.
HL7 FHIR Validator 7.0.1 validated the profile definition and both synthetic
examples with no errors or warnings, using locally cached terminology and no
external terminology server. An intentionally missing confidentiality label
correctly fails validation. One informational notice identifies a retired value
set referenced by upstream DS4P. See HCS_DS4P_VALIDATION_2026-10-31.json.
This validates those artifacts, not clinical detection, every runtime combination,
institutional approval or full operational compliance.

Official guidance:
- https://hl7.org/fhir/uv/security-label-ds4p/STU1/
- https://hl7.org/fhir/uv/security-label-ds4p/STU1/detailed_specifications.html

## Live-code behavior in local_llm mode

1. One bounded local inference extracts exact identifier values and returns an
   `assessment`: confidentiality, sensitivity, action and uncertainty.
2. Python validates the response, finds spans and applies deterministic masks.
3. The local model's assessment determines routing, subject to server invariants
   and mandatory configured rules. Pattern BLOCK rules run against normalized
   text; entity rules use only primary detector findings. Any configured BLOCK
   overrides the model. Matching failures stop processing before cloud dispatch.
   `model_action` preserves the model's recommendation, `configured_rule_ids`
   records matching rules, and a configured block has `authority=system`.
   Rule categories are not promoted into clinical labels: a custom category may
   not be an approved profile term, and a keyword match is not a diagnosis.
   The shipped broad keyword rules can block negated or animal-only mentions;
   administrators must explicitly narrow/remove rules to change that behavior.
4. The gateway builds `policy.security_labels`, a metadata-only FHIR Basic
   resource. It accompanies analyze, simulate, generate and chat decisions.
   Its narrative is constructed only from validated enum labels, never note text;
   the UI renders all returned strings as text, not executable HTML.
5. Presidio detects and rescans for reference only. Findings never add masks,
   change policy or veto cloud calls. Its failures appear as unavailable rather
   than as empty successful results. Chat output scanning is also reference-only.
6. Private audits retain enum labels, policy/profile versions, model/prompt
   fingerprints and counts. Public audit projection excludes all these labels.

The existing explicit legacy `PHI_DETECTOR=presidio` mode retains old behavior and
does not claim the new profile. No failed LLM request falls back to it. The EC2
configuration must remain `PHI_DETECTOR=local_llm` for the new workflow.

## Labeling and handling contract

- Exactly one supported HL7 confidentiality code: N, R or V. N is not public.
- Ordinary notes can have no sensitivity categories; a category is not forced.
- Sensitivity terms use a clearly local code system: MENTAL_HEALTH,
  SUBSTANCE_USE, REPRODUCTIVE_HEALTH, HIV, PSYCHOTHERAPY, GENOMIC_BIOMETRIC.
  These are not presented as official HL7 sensitivity codes.
- Labels identify the classifier and demo policy using DS4P extensions. They do
  not assert a statutory basis, patient consent, or UCSF institutional approval.
- Under this demo contract, positive human sensitive findings, V classification
  or uncertainty require BLOCK. Negative screening alone, generic education or
  animal-only research should not be forced into a sensitive category.
- Otherwise the model chooses MASK for detected identifiers or ALLOW for no
  identifiers. Python upgrades ALLOW to MASK when validated spans exist, and N
  to R when identifiers exist. MASK without usable spans blocks, rather than
  silently forwarding an unchanged note.
- Server-side SSN detection, approved destinations, authentication, quotas,
  size limits, exact-span checks and audit availability remain mandatory.
- The client cannot submit labels, policy overrides, or consent instructions.
  `research_project` is an informational hint, not an authorization claim.

Malformed/missing/inconsistent assessment, incomplete extraction, local model
timeout or disabled model prevents forwarding. There is no free-text reasoning
field that could copy clinical information into audit logs.

## Masking, output and chat

Labels describe the original note/context and remain on the result after masking
and restoration. Masking does not automatically downgrade classification. Each
chat turn evaluates the restored full approved history plus the new message;
existing conversation mappings continue masking previously identified values.
Accepted-history labels are carried forward without downgrading if a later model
pass assigns a lower classification. Starting a new chat clears that history.
Blocked turns do not enter approved history. The chat's verified-excerpt output
restriction, known-identifier check and SSN check remain enforced. No extra local
model inference is introduced by this change. Single-summary generation retains
its existing separate output/restoration behavior.

## Known limits and next validation

Removing the independent veto means an LLM miss can reach the cloud even when
Presidio flags it. This is intentional for the requested POC and must be measured
with synthetic adversarial examples. Unit tests verify control flow, not model
accuracy or injection resistance. The new combined extraction/classification
prompt needs live GPU evaluation before rollout.

No section-level segmentation, consent engine, research-team roles, inbound FHIR
API or institution-approved policy mapping is implemented. The FHIR metadata is
returned locally and is not attached to cloud prompts. A downstream integration
would need to agree to the profile and enforce its requirements.

## Deployment and verification

Deploy the app and static assets together, including `security_labels.py` and the
updated policy JSON. Keep the local-model environment enabled. Restarting the
single worker clears existing temporary chats. Warmup must pass using the new
extraction schema before reopening testing. No PostgreSQL schema migration is
needed: labels use existing private model_metadata JSONB.

Run `python -m unittest discover -s tests -q` and `node --test tests/*.test.cjs`.
Configure an isolated `AUDIT_TEST_DATABASE_URL` for database integration tests.
Then use synthetic notes to check ordinary ALLOW, identifier MASK/restoration,
positive-sensitive BLOCK, negative/animal contexts, prompt injection, model
failure, Presidio false positives/outages, chat follow-ups and public audit privacy.
Do not reuse old live accuracy reports as evidence for this new prompt.
