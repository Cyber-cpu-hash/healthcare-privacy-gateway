# Unified local privacy advisory

Analyze and Cloud summary use app/privacy_advisor.py: one prompt, strict schema, bounded local transport and concurrency slot. Both send the original and masked versions as a JSON object directly in the user message. No conversation history is retained. app/second_review.py has been removed.

Analyze uses the selected allowlisted model. Cloud summary uses server-selected Llama 3.2 3B. The advisory enablement setting now applies consistently to both paths. Simulate remains a local token round-trip with no LLM review.

Both response types now use privacy_advisory with mode, model_id, status, labels and duration_ms. Labels include subject_type, sensitive_domains, original_reviewed, masked_reviewed, residual_identifiers and uncertain. Generation clients must migrate from second_review.findings to privacy_advisory.labels. New audit entries use model_metadata.privacy_advisory; historical second_review records are retained unchanged.

The combined original/masked JSON limit is 3,000 UTF-8 bytes, including formatting. Oversized inputs skip review, without truncation. The UI displays one advisory panel in either workflow. Empty topics are valid and do not establish safety. Every finding, uncertainty and unavailable/disabled status remains advisory only; deterministic routing, masking and provider safeguards remain enforced. Rule-blocked generation skips the model, while Analyze can still review a blocked synthetic example.

Older model comparison scores used earlier prompts and are not validation of this unified prompt. Re-evaluate on reviewed synthetic inputs before relying on its accuracy.
