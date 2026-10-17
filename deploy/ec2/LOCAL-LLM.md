# Local classifier runtime on EC2

Updated on 2026-10-10 (America/Los_Angeles), after resizing the existing EC2 to m7i.xlarge (4 vCPUs, 16 GiB RAM):

- Ollama 0.40.2, official Linux amd64 distribution.
- Gemma 3 `gemma3:1b`, download approximately 806 MB, model ID `97558784bdc9`.
- Llama 3.2 `llama3.2:3b`, approximately 2.0 GB, model ID `a80c4f17acd5`.
- MedGemma 1.5 `medgemma1.5:4b`, Q4_K_M, approximately 3.3 GB from the Ollama library.
  Observed API manifest digest: `e3cf59767d36adbb14be97de6861bff4ef19b51d0f6f7606aa3723218738bfe1`.
- Qwen3 `qwen3:1.7b` was removed. Gemma remains for comparison; only one model loads at a time.
- API: `http://127.0.0.1:11434`, accessible only from the EC2 host.
- Model directory: `/var/lib/ollama/models`, separate `ollama` service account.
- Startup: systemd `ollama.service`, enabled across reboots.

Tester-selectable local models are enabled as an **advisory-only review on `/analyze`**. The review does not
change OpenAI generation, Presidio, HCS decisions, or cloud forwarding policy.
`/simulate` and `/generate` do not call the local reviewer.
The Gemma installation check returned a response in 4.35 seconds, but incorrectly
classified a mixed human/animal note as human. Runtime operation is verified;
classification accuracy is not. The previous Qwen checks do not validate Gemma.

MedGemma was evaluated on 16 synthetic notes using the same structured prompt and
schema as Gemma, with two CPU threads. It classified subjects correctly in 15/16,
but returned an empty sensitive-domain list in every case, missing all seven
positive cases. The median response time was 6.57 seconds, maximum 34.59 seconds.
Moving the instructions into the user message was also tested; see evaluation
reports for results. These small tests do not validate privacy routing or clinical use.
Gemma's earlier latency measurements used a different instance and one thread,
so they are not a controlled speed comparison.

Llama 3.2 3B was evaluated with the same 16 structured cases and two CPU threads:
14/16 subject classifications, 10/16 exact sensitive-domain sets, and 10/16 fully
correct outputs. All responses had valid structure. It followed the malicious
instruction inside one synthetic note and missed mental-health content in a mixed
human/animal note; these failures preclude using these results to authorize egress.
Median latency was 2.59 seconds (maximum 10.82 seconds). The simpler subject-only
prompt passed 5/8 cases, misclassifying both animal-only examples as mixed and
the human mental-health example as uncertain.
Service memory peaked at approximately 2.62 GiB, with no memory-pressure or OOM
events during this check. Reports are saved under `evaluation/llama32-3b-*.json`.

## Controls

`ollama.service` configures localhost binding, disables cloud features, sets one
parallel request and one loaded model, a queue of two, and a default 2,048-token
context. API clients can override some model defaults; integration must enforce
its own input/output bounds and timeout. Do not silently truncate long clinical notes.

Systemd limits memory to 8 GiB (reclaim threshold 7 GiB) and CPU to two cores equivalent, with a lower CPU
scheduling weight. Models unload after 60 seconds idle by default. Core dumps
are disabled. The service receives no gateway API keys or database credentials.

The `ollama-local-network.conf` drop-in denies IP traffic except loopback. It is
installed **after** downloading the model. Keep port 11434 closed in AWS and do
not add an Nginx proxy for it. Ollama's loopback API is unauthenticated: trusted
local processes can access it. Do not expose it to testers or browsers.

## Check and operate

Run through SSH:

```sh
ollama --version
ollama list
ollama ps
curl --fail http://127.0.0.1:11434/api/version
sudo systemctl status ollama --no-pager
sudo journalctl -u ollama -n 30 --no-pager
sudo systemctl stop ollama
sudo systemctl start ollama
```

Stopping Ollama does not stop the existing gateway. No additional EC2 instance
or GPU was provisioned. The current M7i instance does not use T3 CPU credits.
Explicit inference requests with `num_thread: 1` still use one thread; the higher
CPU allowance does not override client settings. Benchmark thread counts before
broader use. Extra CPU capacity does not address the observed classification errors.
During MedGemma evaluation, service memory peaked at approximately 5.05 GiB with
no out-of-memory events. The initial 5 GiB reclaim threshold caused memory pressure;
it was raised after evaluation. The tester integration uses a 4,096-token context
and required the current 7/8 GiB thresholds to avoid memory pressure during loading.

## Tester advisory mode

Set `LOCAL_PRIVACY_ADVISORY_ENABLED=true` in the protected gateway environment
file and restart `healthcare-gateway` to enable; set it to `false` to disable.
The deployed instance has this enabled. Use synthetic or already de-identified
notes in the authenticated **Analyze PHI** workflow at `/app/`.

The **Local privacy model** dropdown selects MedGemma 1.5 4B, Llama 3.2 3B,
or Gemma 3 1B. API callers can set `local_model` on `/analyze` to
`medgemma1.5:4b`, `llama3.2:3b`, or `gemma3:1b`; omission preserves the
MedGemma default. Other model IDs are rejected with HTTP 422. `/generate` and
`/simulate` reject this field. Selection cannot change the server endpoint,
trigger a download, enable cloud models, or modify inference limits. The
selected model is included in responses and audit metadata even when review
is skipped or unavailable. Switching models may take additional loading time.

The response includes `privacy_advisory` with a bounded status, model ID,
duration, and validated subject/topic labels. The UI explicitly describes each
model's observed limitations. An empty topic list is not a safe-data
determination. Model output never changes the existing policy action or masking.

Limits: 3,000 UTF-8 bytes of original note text, 4,096-token context, 128 output
tokens, two inference threads, one concurrent local review, 16 KiB response
body, 20-second socket timeout, and an isolated worker with a 25-second deadline.
Longer notes are analyzed normally but receive `input_too_long` for the advisory;
they are not silently truncated. Busy, malformed, or timed-out reviews return
an explicit status without exposing raw model output or exception details.

The fixed local endpoint receives original note text for context, but no API key,
project ID, or restoration map. No external service is called by this review.
PostgreSQL stores only the validated advisory fields under
`model_metadata.privacy_advisory`, alongside the existing request ID and tester
metadata. No note text, prompt, free-text reasoning, or token mapping is logged.

## Synthetic API example

```sh
curl --fail http://127.0.0.1:11434/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"model":"gemma3:1b","stream":false,"messages":[{"role":"user","content":"Classify this synthetic note as human, animal, or mixed: Mouse NHP-08 received material from a human donor. Return only the category."}],"options":{"num_ctx":2048,"num_predict":32,"num_thread":1,"temperature":0},"keep_alive":"60s"}'
```

Use only synthetic/de-identified data until the classifier and policy are evaluated.
Its output is advisory evidence, not proof of consent, legal applicability, or
permission to exempt an entire record from masking. Start integration in observation
mode with strict output validation and trusted source metadata.

## Maintenance

The base unit is installed at `/etc/systemd/system/ollama.service`; the network
drop-in is `/etc/systemd/system/ollama.service.d/local-network.conf`.
Model pulls are intentionally blocked during normal operation. For a planned
model update, stop the service, temporarily move that specific drop-in out of the
drop-in directory, reload systemd and start, pull the approved model, then restore
the drop-in, reload and restart. Do not process notes during this maintenance window.
Verify network restrictions again afterward. Never broadly disable host firewall rules.

Keep the runtime version and model digest recorded when updating. Download
packages from the official source and review release/security notes. The initial
download SHA-256 was `726bee78706c281b0eeef00746efe51a044d71c592c3f0b195820707f31fdf04`;
this is a locally recorded checksum, not an independently verified publisher signature.

References: [Linux installation](https://docs.ollama.com/linux),
[Ollama configuration](https://docs.ollama.com/faq),
[Gemma 3 1B](https://ollama.com/library/gemma3:1b).
[MedGemma 1.5 4B](https://ollama.com/library/medgemma1.5:4b).
[Llama 3.2 3B](https://ollama.com/library/llama3.2:3b).


## October 11 m7i.xlarge resource tuning

Ollama is capped at 300% CPU (three CPUs' worth). Inference remains at two threads:
three-thread tests were slower, including a warm Llama comparison (about 6.2
seconds with two threads versus 6.8 seconds with three). The CPU quota is a
ceiling, not a reservation or requirement to use three threads.
The 7 GiB memory high threshold, 8 GiB hard cap, one loaded model and one parallel
inference remain unchanged. Both service default and advisory requests keep the
model loaded for five minutes after use. Switching models can still require loading.

Local advisory HTTP timeout is 35 seconds and its isolated worker deadline is
40 seconds. The shared runner accepts a caller-specific deadline; cloud generation
retains its 25-second default. Nginx waits up to 90 seconds for an upstream read,
and the browser aborts at 105 seconds, allowing for serial advisory plus cloud
processing and database/masking overhead. These transport limits are not a single
whole-request server deadline. Upload limits and rate/concurrency quotas remain.

Input remains 3,000 UTF-8 bytes for the original/masked JSON pair, context 4,096
tokens, output 128 tokens. Resource tuning does not establish better privacy
classification. Compare speed and availability separately from model accuracy.


## October 13: two-minute local review timeout

The deployed local advisory now has a 120-second HTTP timeout and a 120-second
isolated-worker deadline for the whole review (including model metadata checks).
Worker cleanup may take a small additional interval. Cloud generation retains
its 25-second deadline. Nginx upstream read timeout is 180 seconds and the browser
abort timeout is 195 seconds, allowing serial local review plus cloud processing
and other request overhead. Upload timeouts are unchanged.

This change supersedes the October 11 timeout values above. Context remains
4,096 tokens; combined original/masked input remains capped at 3,000 UTF-8 bytes.
The experimental 16,384-token context and larger input allowance are not enabled.
Longer notes still report input_too_long. Advisory results do not change routing.
A long local review occupies the existing single local-review slot until completion
or deadline; other local reviews may report busy. No retries or concurrency
increases have been added.


## October 13: 16K context trial enabled

Advisory requests explicitly set num_ctx=16384 for all three allowlisted local
models. This request-level setting overrides Ollama's service default. Response
validation derives its prompt-token ceiling from num_ctx minus the 128-token
output allowance instead of using the previous hard-coded 3968 threshold. The
inference configuration hash changes to identify this trial in advisory audit rows.

The combined original/masked input limit remains 3,000 UTF-8 bytes; increasing
context alone does not admit larger notes. The 120-second local deadline, two
threads, single-review concurrency and advisory-only behavior remain unchanged.
Earlier 16K tests showed roughly 7 GiB Ollama memory use and unreliable topic
classification. This trial is additional capacity, not improved detection evidence.


## October 13: larger advisory input trial enabled

The combined original/masked JSON limit is now 45,000 UTF-8 bytes, including JSON
formatting, superseding the 3,000-byte limits above. The clinical note remains
limited to 20,000 characters. A same-length ASCII original and masked pair fits;
Unicode or expanded masking placeholders can exceed the byte ceiling and still
report input_too_long. Inputs are not truncated to meet this byte limit.

Context remains 16,384 tokens and local review deadline remains 120 seconds.
The byte allowance is not a guarantee of token fit or completion. The observed
20,000-character synthetic cases exceeded two minutes, and completed smaller
cases had missed findings. Timeout/unavailable/oversized statuses remain advisory
and do not override deterministic routing. UI guidance now reflects 45,000 bytes.
