# Local LLM context-capacity experiment — October 13, 2026

## Outcome

Do not enable 16,384-token context for the full 20,000-character input allowance under the current server limits. The 500-character control completed, but every tested note of 5,000 characters or more timed out. Production settings were not changed.

## Configuration

- EC2 m7i.xlarge, default Llama 3.2 3B, existing privacy advisory prompt.
- Experimental context: 16,384 tokens. Two inference threads, 128 output tokens.
- Existing 35-second HTTP timeout; Ollama memory high/max remain 7/8 GiB and CPU quota 300%.
- Fixed loopback Ollama endpoint. No cloud calls or real patient data.
- Direct evaluation bypassed the 3,000-byte production input guard only within the standalone test runner.
- Synthetic original/masked pairs intentionally retain a phone number and explicit HIV treatment information. Sensitive material was positioned at the start, middle or end. Both versions contain identical text for this residual-identifier test.

## Results

| Original characters | Finding position | Paired JSON bytes | Result | Seconds | Observed peak Ollama memory (GiB) |
| ---: | --- | ---: | --- | ---: | ---: |
| 500 | middle | 1030 | complete | 20.69 | 6.99 |
| 5000 | middle | 10030 | TimeoutError | 35.04 | 7.00 |
| 10000 | middle | 20030 | TimeoutError | 35.04 | 7.00 |
| 20000 | start | 40030 | TimeoutError | 35.03 | 7.00 |
| 20000 | middle | 40030 | TimeoutError | 35.02 | 7.00 |
| 20000 | end | 40030 | TimeoutError | 35.04 | 6.70 |

The short control detected the exposed phone number and HIV topic but also added mental-health, substance-use and reproductive-health labels without support. Longer notes returned no validated labels, so beginning/middle/end detection accuracy could not be measured.

## Interpretation and limits

A 20,000-character English note plus its same-length counterpart occupied 40,030 UTF-8 bytes including JSON formatting, before system instructions and model-specific chat framing. This supports the rough character-budget calculation, but does not establish token fit. Timed-out calls returned no prompt-token counts, and the runner cannot prove that arbitrary notes would avoid truncation.

Ollama reached approximately its 7 GiB soft memory threshold. That observation alone does not establish memory pressure as the cause of the timeouts; CPU processing, model loading and cache state also affect timing. No memory or deadline limits were raised for this experiment. The six requests were serial, in ascending size, and not repeated; this is a capacity smoke test, not a controlled accuracy benchmark.

Increasing the context alone does not make full-length synchronous review usable with the current deadline. A future experiment could assess bounded chunks or asynchronous review, with explicit treatment of cross-chunk context and incomplete coverage. Neither approach was deployed.

## Artifacts

- `test_local_context_capacity.py`: reproducible synthetic experiment.
- `local-context-capacity-2026-10-13.json`: timings, configuration/model hashes, memory samples summarized as per-call peaks, and validated control output.

Production retains 4,096 context tokens, a 3,000-byte combined advisory-input limit, and advisory-only behavior. The clinical-note input allowance remains 20,000 characters.
