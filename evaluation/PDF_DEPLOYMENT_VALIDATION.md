# Protected Chat PDF deployment validation

Validated during the November 1, 2026 deployment session (UTC).

The initial bubblewrap design was replaced with a socket-activated systemd
service. No unconfined AppArmor exception was installed; the temporary confined
bubblewrap profile was removed. Global AppArmor user-namespace restrictions remain
enabled. The parser has a separate filesystem root, read-only runtime/parser
mounts, no provider credentials, zero capabilities, seccomp, no new privileges,
no network access, no child processes, and bounded memory/CPU/runtime.

Results:

- EC2 backend suite: 284 tests, 280 passed, four database tests skipped (separate
  test-database configuration required). Includes real socket sandbox extraction
  and active-content rejection, plus seven PDF API tests.
- Frontend suite: all 37 tests passed.
- Independent probe using the parser service's sandbox settings: host credentials
  and gateway files invisible; provider environment absent; writes to runtime,
  root and temporary paths blocked; network and fork blocked; zero effective and
  bounding capabilities; seccomp and no-new-privileges active.
- Actual HTTPS endpoint: plain text PDF 200; JavaScript PDF 422; encrypted PDF
  422; second document in the same chat 409; synthetic chat closure 200.
- No LLM calls made by the HTTPS PDF test. Synthetic PDF bytes were generated in
  memory, not saved. Nginx's upload-body directory was empty after these requests.
- PostgreSQL endpoint migration applied; Nginx configuration valid; gateway and
  PDF socket active. Swap disabled and gateway core dumps disabled.

This verifies the tested controls, not that all PDFs are safe. Extraction may
reject legitimate complex documents. Scanned-only pages, forms, annotations,
attachments and encrypted PDFs are unsupported. Text remains untrusted and only
passes through PHI masking/policy checks when the user sends the chat message.
No real clinical data was used. Repeat isolation checks after OS/runtime changes.

## Follow-up hardening

- Added conservative prompt-injection tripwires before PDF preview and before
  typed/pasted content reaches model processing. They reject explicit bypass
  instructions instead of rewriting them. Hardened the local detector prompt;
  Presidio remains reference-only. These patterns are not a complete defense
  against obfuscated, multilingual or novel prompt injection.
- Added per-tester PDF cooldown (20 seconds), three attempts per ten minutes,
  and ten global attempts per minute. Failed attempts count; new chats do not
  reset the allowance. Existing durable daily processing quotas remain in force.
- Added a background real-parser probe every minute and stale-result expiry.
  `/ready` includes PDF readiness; `/health` remains process liveness. Public
  polling cannot trigger workers. Socket/transport and malformed-JSON failures
  return service-unavailable rather than describing a valid PDF as invalid.
- Updated EC2 suite: 291 tests, 287 passed, four database tests skipped.
  Frontend suite: 37 passed. Includes prompt tripwires/negative controls,
  per-tester/global limits, outage handling and cached/stale readiness tests.
