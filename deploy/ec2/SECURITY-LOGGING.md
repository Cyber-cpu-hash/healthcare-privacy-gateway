# Security events

Security logging works independently of PostgreSQL audit logging. Application
events are JSON lines in `/var/log/healthcare-gateway/security.jsonl` on EC2.
Without `SECURITY_LOG_FILE`, local development writes events to stderr.

Recorded events include authentication failure/misconfiguration, oversized bodies,
upload timeouts/disconnects, unsupported encoding, validation failures, rate limits,
capacity rejection, missing routes/wrong methods, policy blocks, processing errors,
and audit-store failures. Successful routine requests are not security events.

`authentication_rate_limited` records throttled failed-key attempts. Missing,
duplicate, oversized and incorrect keys share a 20-failure/IP/60-second fixed
window by default; subsequent failures return 429 with `Retry-After`. No submitted
key or key hash is logged. Valid keys remain usable from the same IP.

Each app event includes UTC time, event type, server-generated request ID, a known
endpoint label (unknown paths become `other`), HTTP status, duration, client IP,
and authenticated tester label when available. It excludes raw API keys, key
hashes, patient text, token mappings, query strings, arbitrary URLs, headers,
exception details, and clinical sensitivity classifications. Failed keys cannot
be attributed to a tester. Tester labels must not contain patient information.

Nginx records HTTP 4xx/5xx responses, including requests it rejects before FastAPI,
in `/var/log/healthcare-gateway-edge/security.jsonl`. These records contain only
timestamp, component, fixed event name, status, client IP, request ID, and duration.
An app rejection can appear in both logs; matching request IDs correlate them.
Nginx-generated rejections have their own IDs. TLS handshake failures are not
covered by these HTTP event logs. HTTP redirects are not logged as security events.

Nginx overwrites forwarded client headers; Uvicorn trusts proxy headers only from
loopback. Do not expose Uvicorn publicly or broaden its trusted-proxy addresses.
Client IPs are security metadata: restrict access and avoid sharing raw logs.

## Read logs on EC2

```bash
sudo tail -n 30 /var/log/healthcare-gateway/security.jsonl
sudo tail -n 30 /var/log/healthcare-gateway-edge/security.jsonl
```

The app log rotates at 5 MiB and retains three backups (roughly 20 MiB total).
The Nginx rotation timer checks every 15 minutes, rotates above 5 MiB, and retains
three backups. Nginx logs can exceed 5 MiB between checks; this is not a hard disk
quota. Retention is size-based, not a guaranteed number of days. Logs are local,
not tamper-proof or centralized, and do not send alerts automatically.

## Install/update

- Install the updated app and `healthcare-gateway.service`. Its `LogsDirectory`
  creates a private writable log directory under systemd's filesystem restrictions.
- Add `SECURITY_LOG_FILE=/var/log/healthcare-gateway/security.jsonl` to the existing
  root-only `/etc/healthcare-gateway.env`, preserving keys and other settings.
- Install `nginx-security-events.conf` in `/etc/nginx/conf.d/` before enabling the
  updated proxy snippet. Create `/var/log/healthcare-gateway-edge` with owner
  `root:www-data`, mode 0750 (workers need directory traversal when reopening),
  and the log file with owner `www-data:adm`, mode 0640.
- Install `security-logrotate.conf` as `/etc/healthcare-gateway-security-logrotate.conf`
  and its service/timer under `/etc/systemd/system/` using the provided filenames.
  Enable `security-logrotate.timer` after `systemctl daemon-reload`.
- Run `nginx -t`, restart the app, and reload Nginx. Verify invalid keys and
  oversized requests produce events without echoing submitted secrets or text.
