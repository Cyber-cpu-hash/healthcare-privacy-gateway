# Protected Chat PDF extraction

The same sandbox and authenticated route now accept a single PDF **or Word
(.docx)** per conversation. Word input uses its Office Open XML MIME type.
The gateway verifies the signature and the worker validates the package.
Only body paragraphs and table cells are previewed. There is no Word page
count. Both formats share the existing 2 MiB upload, 18,000-character text,
cooldown and daily limits. The worker rejects unsupported parts, external
relationships, macros, embedded objects, comments, revisions and hidden-text
formatting. Word packages are limited to 64 entries, 4 MiB per part and 8 MiB
total uncompressed size. No archive member is extracted to disk.
The parser measures actual decompressed bytes and verifies each stream's end,
declared size and checksum, including the thumbnail. It accepts a conservative
subset of Word formatting. Explicit text colors must be black or automatic,
explicit text sizes must be 8–72 points, and unsupported text effects, shading
or layout features cause rejection. Checks include document defaults, applied
styles and their inherited styles. The preview shows the extracted plain text.
The XML parser enforces 60,000 elements across all parts and at most 64 open
elements during parsing. Paragraph line spacing, when explicit, must be
automatic and between one and three lines. Space before or after a paragraph
is limited to 72 points or three lines. PDF page streams and referenced Form
XObjects are checked for text rendering modes outside 0–2 before extraction.

Legacy .doc, macro-enabled .docm, headers/footers, images in the document body and other
complex layouts are unsupported. The readiness probe exercises the shared
worker with a synthetic PDF.

This optional feature is disabled by default (`PDF_UPLOAD_ENABLED=false`). It
requires Linux and the dedicated systemd socket sandbox; there is no in-process
or unsandboxed fallback. No AppArmor namespace exception is needed.
Only synthetic or already de-identified documents should be used for this demo.

## Behavior and limits

- One successfully extracted PDF per chat; start a new chat to use another.
- Maximum 2 MiB, 20 pages and 18,000 extracted characters. The combined question
  and document must also fit the existing 20,000-character chat input limit.
- Text PDFs only. Encrypted PDFs, empty/scanned pages, forms, annotations,
  attachments, JavaScript and external actions are rejected. No OCR or document
  repair is performed, and oversized text is not silently truncated.
- Upload uses a raw `application/pdf` request, not multipart temporary files.
  The file name is not sent. Bytes travel through memory and pipes only.
- The parser runs without network access or gateway credentials, with read-only
  runtime mounts, zero capabilities, seccomp syscall filtering, a 512 MiB memory
  limit, five CPU seconds and an eight second wall-clock deadline. The parser
  cannot create child processes or namespaces. Only one extraction runs at a time.
- An extraction attempt consumes one unit of the existing per-tester local daily
  allowance. Sending the extracted text subsequently uses the ordinary local
  review allowance too. Authentication and normal request rate limits apply.
- PDF parsing attempts have an additional 20-second per-tester cooldown and a
  three-attempt limit per ten minutes. Across testers the limit is ten per minute.
  Failed attempts count, and starting a new chat does not reset these limits.
  These short-window limits are process-local; restart resets them, while the
  existing PostgreSQL daily allowance persists.
- Explicit privacy-bypass instructions, output-schema manipulation and selected
  model role markers are rejected before extracted text is returned. The same
  tripwires run before model processing for typed/pasted requests. Text is never
  silently rewritten to remove suspicious instructions. This conservative rule
  set can reject legitimate quoted material and does not detect every injection.
- Extracted text is returned to an editable-request preview (the document preview
  itself is read-only). It is not stored in chat history until the user sends it.
  Sending uses the same PHI detection, masking, policy and cloud safeguards as a
  typed message. Extraction alone does not call either LLM.
- Audit records contain outcome and page/character counts, not document bytes,
  file names or document text. Ordinary chat retention applies after sending.

This is constrained text extraction, not a guarantee that a PDF is malware-free.
Text may contain malicious instructions and remains untrusted input. The parser
does not execute PDF scripts. Parser/kernel vulnerabilities remain a residual
risk. Keep Ubuntu and the pinned parser dependency patched.

## Enable on EC2

1. Install the updated application requirements (including pinned `pypdf`) in
   its virtual environment. Install `gateway-pdf.socket` and
   `gateway-pdf@.service` into `/etc/systemd/system/`, and `pdf-sandbox.conf`
   into `/etc/systemd/system/healthcare-gateway.service.d/`. Create the empty,
   root-owned directory `/var/lib/gateway-pdf-root` (mode 0755). Review the
   read-only mount paths in the service: the supplied unit targets Ubuntu 24.04,
   Python 3.12 and `/opt/healthcare-privacy-gateway`. Run
   `systemctl daemon-reload` and `systemctl enable --now gateway-pdf.socket`.
   The root-owned socket permits only the gateway group; it accepts PDF bytes,
   never commands or file paths. Each connection launches a fresh dynamic-user
   parser with no gateway environment file and no persistent writable storage.
2. Apply `sql/010_pdf_audit.sql` using the database migration/admin account, as
   with earlier audit migrations. Do not grant migration privileges to the app.
3. Apply the `/chat/pdf-text` location from `nginx-gateway-proxy.conf`, run
   `sudo nginx -t`, then reload Nginx. It disables request/response buffering and
   caching for this route, sets a 2 MiB body bound and disables request body
   files. Do not enable another proxy, WAF capture or debug logger that persists
   request/response bodies.
4. Keep the gateway systemd `LimitCORE=0` setting and disable swap persistently
   on this dedicated host. Check `swapon --show` is empty. Plan memory capacity
   before disabling swap; avoid changing a shared host without reviewing its
   other workloads. Startup refuses enabled PDF uploads with swap or core dumps.
5. Under the **gateway service account and its systemd restrictions**, run the
   tests in `tests/test_pdf.py`, including `PdfSandboxTests`. The Linux test
   must pass, not skip. It verifies real extraction and active-content rejection.
   Run `tests/pdf_isolation_probe.py` in a one-off service with the same sandbox
   properties (read-only bind the probe as its entry point; journal only its
   boolean results). All checks must pass: no host secrets, file writes, network,
   child processes or capabilities, and active seccomp/no-new-privileges.
   Never expose this probe as an HTTP endpoint or replace the live parser with it.
   Also run the PDF route and frontend regression tests. Do not disable AppArmor
   or global namespace restrictions; systemd creates the namespaces, and the
   parser itself has no namespace permissions.
6. Set `PDF_UPLOAD_ENABLED=true` in the protected server environment file and
   restart the gateway. Check startup and test a small synthetic PDF through
   HTTPS, then verify encrypted and active-content PDFs are rejected. Confirm
   no request-body temporary files or body logs are created at the proxy.

If any sandbox or storage check fails, leave `PDF_UPLOAD_ENABLED=false`.
Windows development runs deliberately skip the actual Linux socket sandbox test;
passing the other tests alone is not sufficient to enable production uploads.

`/health` is process liveness. `/ready` reports both `local_model` and `pdf`, with
HTTP 503 if either enabled component is unavailable. A background task extracts
a tiny synthetic PDF every 60 seconds; checks skip while a user owns the parser,
and successes expire after 150 seconds. Public readiness reads only cached state
and never starts extraction. The synthetic probe uses no tester quota or LLM.
Transport failures/invalid worker responses are reported as PDF service outages;
an explicit parser rejection is an invalid/unsupported document response.

No application-level file persistence is used. This does not promise secure
erasure of Python/browser memory or protect against host-level memory snapshots.
The browser retains extracted text in the current draft until sent/removed or
the chat is cleared. File bytes and extracted text must never be added to logs,
crash reporting, request tracing or backups.
