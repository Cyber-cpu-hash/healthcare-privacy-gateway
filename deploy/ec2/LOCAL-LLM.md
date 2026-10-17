# Local privacy models on the GPU server

Target deployment: existing Ubuntu EC2 upgraded to g5.2xlarge (A10G, 8 vCPUs,
32 GiB host RAM). Model review stays advisory-only and never changes masking,
routing, or permission to forward. Use synthetic or de-identified test notes.

## Models and API

- `gemma3:12b`: Gemma 3 12B, quantized Ollama library model.
- `llama3.1:8b`: Llama 3.1 8B, quantized Ollama library model.

Gemma 3 12B is the default, selected from the 2026-10-17 synthetic comparison.
The UI does not select a model. Both `/analyze` and `/generate` use the
server-configured `LOCAL_PRIVACY_MODEL` (default `gemma3:12b`). Client
`local_model` fields are rejected with HTTP 422, including approved installed
models. `/simulate` does not invoke a local model. Configuration accepts only
`gemma3:12b` and `llama3.1:8b`; unapproved IDs fail startup rather than triggering
a download or cloud fallback. Model identity remains visible in result/audit metadata.

To switch manually, set `LOCAL_PRIVACY_MODEL=llama3.1:8b` (or `gemma3:12b`) in
`/etc/healthcare-gateway/local-model.env`, then restart `gateway-model-warmup.service` and
`healthcare-gateway.service`. Stop tester traffic during a manual comparison to
avoid requests from an old gateway process reloading the previous model.
Llama stays installed on disk for operator comparisons.

## Limits

Combined original/masked JSON input: 45,000 UTF-8 bytes. Context: 16,384 tokens.
Output: 128 tokens. Socket and isolated-review deadline: 120 seconds. One review
at a time, one loaded model, queue of two, indefinite model keepalive (`keep_alive: -1`). The
response body is limited to 16 KiB and must pass the strict labels schema.
Input limits are not a guarantee that every possible text fits the token context.

`LOCAL_PRIVACY_ADVISORY_ENABLED=true` enables review. Failed, oversized, busy,
or incomplete reviews return explicit status; they do not change routing.
Model digest and prompt/schema/inference fingerprints are included in audit metadata.

## GPU service

Install a supported Ubuntu NVIDIA server driver and verify `nvidia-smi`.
Keep Ollama on `127.0.0.1:11434` with cloud features disabled. Preserve
`ollama-local-network.conf` so the running inference service has no external
network access. Use a separate loopback-only maintenance process for model
installation while the main service is stopped, then restore the restricted
service before testing. Never expose Ollama publicly.

The g5.2xlarge service allows 20 GiB MemoryHigh, 24 GiB MemoryMax, and CPUQuota
600%, leaving host resources for the gateway and PostgreSQL. These are host
memory limits, not GPU VRAM limits. Verify `ollama ps` shows GPU offload during
inference; installing a driver alone is insufficient proof.

Keep models on persistent EBS storage. A 60 GiB root volume provides room for
both replacements, drivers, and migration overlap. EC2 instance-store storage
is ephemeral and is not used for the database or durable model installation.

## Evaluation and rollback

Run `python -m evaluation.compare_local_advisory --output report.json` on the
Ollama host; it uses only synthetic fixtures and makes no cloud calls. Record
accuracy, residual identifier detection, injection cases, unavailable results,
latency, and long-note behavior. Historical reports retain their original model
IDs and results; do not rewrite them as results for the new models.

Back up application and service files before deployment. Keep old model files
until both replacements pass smoke checks, then remove only the explicitly
retired tags using `ollama rm`. Restoring old application configuration afterward
would also require reinstalling its old model tags.

Sources: [Ubuntu NVIDIA drivers](https://documentation.ubuntu.com/server/how-to/graphics/install-nvidia-drivers/),
[Ollama GPU support](https://docs.ollama.com/gpu),
[Gemma 3 12B](https://ollama.com/library/gemma3:12b),
[Llama 3.1 8B](https://ollama.com/library/llama3.1:8b).

## Startup warmup and readiness

Install `gateway-model-warmup.service` into `/etc/systemd/system/` and
`gateway-model-warmup.conf` as a drop-in under
`/etc/systemd/system/healthcare-gateway.service.d/`. Enable the warmup unit.
It is started with Ollama and restarted with it through `PartOf`; the gateway
waits for the warmup attempt. Warmup uses only a fixed synthetic note, with the
normal prompt/schema/context/deadline, and then checks `/api/ps` for the selected
model, GPU allocation, and 16,384-token context. Failed warmup is visible in
systemd but does not prevent the advisory-only gateway from starting.

For an operator readiness check, run `python -m app.warm_local_model --check`
using the gateway virtualenv and its model-only environment. This only inspects
residency; it does not trigger inference. `/health` continues to report gateway
liveness and must not be interpreted as model readiness. `ollama ps` should
show the configured model with an indefinite expiry. A server or Ollama restart
still requires loading/warmup; keeping the model resident prevents idle unloading,
not hardware faults or deliberate operator eviction.

### Credential separation and recurring checks

Install `local-model.env.example` as root-owned mode 0600
`/etc/healthcare-gateway/local-model.env`, with only
`LOCAL_PRIVACY_ADVISORY_ENABLED` and `LOCAL_PRIVACY_MODEL`. Install
`local-model.conf` under `healthcare-gateway.service.d/` so the gateway reads
the same settings after its credential file. Remove the duplicate model settings
from the main environment file. Warmup and monitoring load only the model file;
they do not need database credentials, cloud keys, or tester keys.

Install `gateway-model-monitor.service` and `.timer`, run `systemctl daemon-reload`,
then `systemctl enable --now gateway-model-monitor.timer` and
`systemctl start gateway-model-monitor.service`. The timer runs five minutes
after the preceding check finishes. Each check verifies residency, runs one fixed
synthetic inference with schema validation, and checks GPU/context readiness.
It does not use patient inputs, call cloud providers, or consume tester quotas.
It uses a small amount of GPU time and can queue behind tester inference.

`GET /ready` returns 200 with `local_model: ready` for a successful check less
than eight minutes old, or `disabled` when explicitly disabled. Failed, missing,
invalid, mismatched-model or stale results return 503 with `unavailable`.
Public requests only read a bounded local status file and cannot trigger inference.
The status is written atomically under `/run/gateway-model-monitor`, mode 0700.
The last completed check is used while a new check runs. A failure can therefore
take one interval plus the 120-second inference timeout to become visible.
This is periodic monitoring, not an instantaneous guarantee or a check of cloud
providers/database health. `/health` remains process liveness.

Inspect `systemctl status gateway-model-monitor.timer` and
`journalctl -u gateway-model-monitor.service`. Failed checks return nonzero and
the next timer run retries. No automatic server restart or email alert is configured;
an external uptime monitor can poll `/ready` for alerts. After a manual model
change, run the monitor once to publish the new model's readiness.

## Daily tester allowances

`LOCAL_PRIVACY_DAILY_REVIEWS_PER_TESTER=100` limits local review attempts across
`/analyze` and `/generate` together, separately for each authenticated tester ID.
The PostgreSQL `local_review_attempts` ledger persists through restarts; atomic
reservations prevent concurrent requests exceeding the limit. The reset is
midnight UTC. Key rotation retaining the tester ID retains its daily usage.

Reserve only after enabled/input-size/concurrency checks. Model failures count;
disabled, oversized and busy reviews do not. Warmup and operator-only synthetic
evaluation are not tester requests and do not consume the allowance. Budget
exhaustion returns advisory status `daily_limit`; budget storage/configuration
failure returns `unavailable` without invoking the model. Existing masking and
routing still apply, including cloud generation when its independent allowance
is available. The audit record includes the skipped-advisory status.

Cloud generation uses `OPENAI_DAILY_REQUESTS_PER_TESTER=100` or
`BEDROCK_DAILY_REQUESTS_PER_TESTER=100`, depending on the configured provider.
Apply `sql/006_local_review_budget.sql` as owner and grant only EXECUTE on
`gateway_audit.reserve_local_review(text, uuid, integer)` to the runtime role.
No note text, keys, or masking mappings are stored in the quota ledger.

## Local caller isolation

Install `ollama-local-access.nft` as
`/etc/healthcare-gateway/ollama-local-access.nft`, owned by root, and install/enable
`ollama-local-access.service`. Install `ollama-local-access.conf` under
`/etc/systemd/system/ollama.service.d/`. The dependency requires the access guard
before Ollama can start. The rules apply in a dedicated nftables table and do not
flush other firewall rules. Reload using `sudo systemctl reload ollama-local-access`.

Only root, healthcare-gateway, and ollama UIDs may connect to port 11434. For
Ollama-owned dynamic worker listeners, replies are dropped unless the initiating
loopback TCP socket belongs to one of those identities. The dedicated conntrack
mark bit `0x40000000` records trusted initiation; other mark bits are preserved.
This covers IPv4/IPv6 loopback traffic without tracking changing worker ports.
Reserve this bit if adding other nftables/conntrack integrations in the future.

Use `sudo ollama ps`, `sudo ollama list`, and other explicitly privileged model
administration commands. An ordinary Ubuntu shell cannot call Ollama directly.
Run evaluations as healthcare-gateway or root, using synthetic data. The existing
external-network block and loopback bind remain in force. This is a Linux UID
boundary, not protection against root or a compromised gateway/Ollama identity.
Do not run unrelated applications under these service accounts.

Verify after a reload/restart with the root-only operational script
`evaluation/verify_ollama_local_access.py`: it checks the API and the current
worker listener as trusted and untrusted local identities. Then run an authenticated
synthetic `/analyze` request and check warmup/readiness. To intentionally remove
this guard, first stop Ollama and warmup, remove the dependency, disable the guard
unit, and delete only `inet gateway_ollama_guard`; never flush the host ruleset.
