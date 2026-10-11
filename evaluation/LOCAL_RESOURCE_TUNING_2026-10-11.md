# Local model resource tuning — October 11, 2026

Applied to the existing EC2 m7i.xlarge (4 vCPU, 16 GiB):

| Setting | Before | Final |
| --- | --- | --- |
| Ollama CPU quota | 200% | 300% |
| Inference threads | 2 | 2 (3 tested and rejected) |
| Model keep-alive | 60 seconds | 5 minutes |
| Local HTTP timeout | 20 seconds | 35 seconds |
| Local worker deadline | 25 seconds | 40 seconds |
| Cloud worker deadline | 25 seconds | 25 seconds |
| Nginx upstream read timeout | 60 seconds | 90 seconds |
| Browser timeout | 75 seconds | 105 seconds |

Memory high/max remain 7/8 GiB; one loaded model, one parallel local inference,
request-size limits, input/context/output bounds, rate limits and cloud quotas
are unchanged. Model findings remain advisory.

## Measurements

Three matched synthetic cases per model completed under the candidate three-thread
settings, but warm calls were generally slower than the previous two-thread run.
The follow-up Llama check measured warm two-thread calls at 6.20 and 6.19 seconds,
versus 6.84 seconds for a warm three-thread call. Thread changes caused model
reloads (about 14 seconds), so those transition calls were excluded from the warm
comparison. These small samples support retaining two threads, not a general
performance claim. The 300% CPU quota is a ceiling, not a dedicated CPU reservation.

All three candidate warmups completed; Llama took 28.30 seconds during one load
and review, beyond the old 25-second worker deadline. The longer timeout improves
availability for such requests; it does not fix classification errors. No cloud
calls or real clinical data were used. Model/prompt/schema hashes and raw timing
samples are in `local-resource-tuning-2026-10-11.json`.

## Validation

154 backend tests passed, including a regression test proving that the local
40-second deadline does not extend the cloud default of 25 seconds. All 10
frontend tests passed. Nginx configuration validated, and gateway, Ollama and
Nginx services were active after deployment. Source and system configuration
backups were created before each deployment.
