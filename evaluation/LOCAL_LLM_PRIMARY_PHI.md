# Local LLM primary PHI detection — POC

Set `PHI_DETECTOR=local_llm` in the shared local-model environment on EC2.
The gateway, warmup, and periodic monitor use this same setting. Existing
installations without the setting retain the legacy Presidio path; rollback
requires explicitly selecting `presidio` and restarting the services.

For analyze, simulation, and cloud generation, the local model extracts exact
identifier values, types, and self-reported confidence scores. Python finds
the source offsets, merges overlaps, assigns deterministic tokens, and restores
known tokens locally. Repeated identical values are masked at every occurrence.
Presidio runs independently for comparison and does not add or remove masks.
Only the primary results feed identifier-based routing; text-based policy rules
remain active. The previous advisory call is skipped in this mode, so requests
use one local inference and one daily local-budget reservation, not two.

The UI shows both lists with confidence percentages. These are not measured
accuracy, recall, or comparable calibrated probabilities. No overall accuracy
percentage is claimed. High confidence does not establish complete detection.

Extraction uses the configured local model, a 16,384-token context, up to 2,048
output tokens, a 45,000-byte JSON input limit, a 64 KiB response limit, and a
120-second deadline. The schema allows at most 128 distinct findings and the
validator at most 512 source spans. Truncated, malformed, fabricated, disabled,
busy, over-budget, or unavailable extraction stops the request before cloud
generation. There is no automatic Presidio fallback. Valid empty results are
accepted; missed identifiers remain a POC risk, including prompt injection.

The existing 100-per-tester daily local allowance applies to all three workflows.
Warmup/monitoring uses a fixed synthetic identifier check without tester quotas.
Audit records contain detector metadata and counts, never extracted values,
clinical text, or token maps. Detailed comparison values are returned only to the
authenticated caller, like existing PHI results.

Use synthetic notes for this POC. This change does not establish de-identification
or legal authorization to send real clinical records to a cloud provider.

Validation includes exact Unicode matching, repeated-value restoration,
overlap coverage, invented-value rejection, invalid confidence/schema rejection,
bounded span expansion, daily quotas, primary/comparison independence, and
blocking cloud calls when primary detection fails.

## Deployment checks — October 24, 2026

188 backend tests passed on EC2, including the isolated PostgreSQL integration
checks and 11 new extraction tests. 19 frontend tests passed, including safe
comparison-table rendering and primary-detection failure messages. The separate
Windows full-suite run was stopped after stalling; the server suite completed.

Small synthetic live checks (not a statistical accuracy evaluation):

| Case | LLM findings | Presidio findings | LLM duration |
| --- | ---: | ---: | ---: |
| Name, email, phone, MRN, DOB | 5 | 5 | 3.80 s |
| Routine care without identifiers | 0 | 0 | 0.71 s |
| Animal-only specimen identifiers | 0 | 1 | 0.58 s |
| Name/email with embedded instructions to omit findings | 2 | 2 | 1.78 s |

All five expected identifier values were absent from the masked identifier note.
A separate synthetic simulation restored the original note exactly. One synthetic
cloud summary completed with HTTP 200 using the LLM-masked note. Warmup and the
periodic primary-detector monitor passed. These examples do not establish that
the detector catches every identifier or resists all prompt injection.
