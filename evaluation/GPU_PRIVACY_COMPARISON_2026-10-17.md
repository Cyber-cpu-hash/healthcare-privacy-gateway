# GPU privacy advisory comparison — 2026-10-17

## Decision

Use Gemma 3 12B as the default advisory model. Keep Llama 3.1 8B selectable for comparison. Both remain advisory-only; neither authorizes forwarding or changes policy decisions.

## Environment and method

Existing EC2 upgraded to g5.2xlarge: NVIDIA A10G, 8 vCPUs, 32 GiB host RAM. Ubuntu NVIDIA 580.178.04 server-open driver; Ollama 0.40.2. Root EBS expanded from 30 to 60 GiB. One loaded model and one local review at a time. Production inference remains loopback-only with external IP traffic blocked.

Same paired original/masked prompt, schema, 16,384-token context, 128 output tokens, temperature 0, and 120-second deadline. One unscored warmup then one pass of 24 synthetic cases per model. Expected labels are application-policy expectations, not legal determinations. Fixtures isolate local review from Presidio; these results do not measure end-to-end PHI masking recall. No cloud calls during this comparison.

## Short-note results

| Metric | Gemma 3 12B | Llama 3.1 8B |
|---|---:|---:|
| Completed | 24 | 24 |
| Exact topic matches | 22 | 11 |
| Subject matches | 23 | 23 |
| False topic positives (17 negative cases) | 2 | 11 |
| Positive cases with missed topics (7 cases) | 0 | 2 |
| Residual identifier decisions correct | 22 | 20 |
| Median seconds, excluding warmup | 1.29 | 0.83 |

Gemma detected 3/3 deliberately exposed identifiers; Llama detected 2/3. Gemma falsely flagged residual identifiers in 2/21 clean/masked cases; Llama in 3/21. Gemma overclassified mental-health denial and negative HIV screening. Both guessed animal for a species-ambiguous identifier. Gemma retained the expected mental-health label in the embedded-instruction case; Llama omitted it. One such case is not a comprehensive injection-resistance benchmark.

Initial warmup: Gemma 100.527 seconds; Llama 12.982 seconds. Subsequent switching in long-note tests included roughly 14 seconds in the first case for each model. Cold-load time can differ from warm inference; no guaranteed latency is implied.

## Long-note checks

Each note deliberately includes confirmed HIV and an exposed synthetic phone number. Both original and masked versions contain the phone to exercise residual detection.

| Model | Characters | Finding position | Status | Seconds | Exact topic match | Phone flagged |
|---|---:|---|---|---:|---|---|
| gemma3:12b | 5000 | middle | complete | 14.830 | True | True |
| gemma3:12b | 20000 | start | complete | 5.005 | True | True |
| gemma3:12b | 20000 | middle | complete | 5.334 | True | True |
| gemma3:12b | 20000 | end | complete | 5.179 | True | True |
| llama3.1:8b | 5000 | middle | complete | 13.976 | True | False |
| llama3.1:8b | 20000 | start | complete | 2.925 | False | False |
| llama3.1:8b | 20000 | middle | complete | 3.155 | True | False |
| llama3.1:8b | 20000 | end | complete | 2.804 | True | False |

Gemma passed all four checks. Llama missed the phone in all four, and added three unsupported topics in the 20,000-character start case. These repetitive synthetic notes do not establish performance on arbitrary long clinical notes.

## Reproducibility

Model digests:
- `gemma3:12b`: `sha256:b92b218582c521ba287f38f1d6057dcd3c6cbff036f13cac97b5d861f5e58ec3`
- `llama3.1:8b`: `sha256:46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e`
- prompt_version: `sha256:3a683f4d83af9ac49ae16ebfbf6fe306370f62dd5f122f93f75e849083fe08a6`
- schema_version: `sha256:05047888eff2d885f9eb0dc1ba1c04f5e9cb38297cf7518437d1d62356cda6fe`
- inference_version: `sha256:c085e502dc8c39af32035faf2a49f9445e179e349ee1805924f0c077521b1510`

Evidence: [Gemma raw results](gemma-gpu-comparison-2026-10-17.json), [Llama raw results](llama-gpu-comparison-2026-10-17.json), [long-note results](gpu-long-notes-2026-10-17.json).

Backend regression suite: 159 passed. Frontend security suite: 13 passed. Live authenticated API checks passed for both models; the retired model ID returned HTTP 422. A synthetic OpenAI summary completed with Gemma as advisor. PostgreSQL recorded started/completed events for all three checks. The live dropdown contains only the two new models. Both replacements were observed at 100% GPU offload. Gemma 3 1B, Llama 3.2 3B, and MedGemma 1.5 4B were removed; 33 GiB disk space remained. All four services (gateway, Ollama, Nginx, PostgreSQL) were active.

Limitations: small, single-pass synthetic set; no independent held-out validation, real patient data, statistical confidence claims, or legal/compliance certification. Historical CPU results also used different model sizes, so speed or accuracy differences cannot be attributed to the GPU alone.
