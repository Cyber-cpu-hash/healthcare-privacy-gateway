# Local second review: advisory only

Enforcement has been disabled at the operator request after excessive false positives in testing. For cloud generation, the local Llama 3.2 3B reviewer still checks the original and masked versions, but its findings, uncertainty, busy status, timeout, invalid response or input limit do not change the rule-based routing decision. The API explicitly returns second_review.mode=advisory; the UI labels the review advisory only.

Deterministic BLOCK decisions remain BLOCK and skip cloud generation. Identifier masking, approved-context checks, quotas, audit requirements and provider safeguards remain enforced. The local reviewer cannot authorize or block forwarding. Findings and review status remain recorded under model_metadata.second_review without clinical excerpts.

The combined input limit remains 3,000 UTF-8 bytes; larger inputs skip the advisory review without truncation. The shared reviewer slot and deadline remain bounded. Advisory processing can still add latency. This small model has demonstrated both false positives and missed identifiers; its output is not proof of de-identification.
