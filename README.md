# Healthcare Privacy Gateway

Local prototype for synthetic or already de-identified clinical notes.

## Run

```powershell
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs. `/analyze` detects, masks, and classifies a note.
`/simulate` demonstrates restoration entirely locally; it does not call an LLM.

## Local round trip

Send this JSON to `POST /simulate`:

```json
{
  "text": "Patient John Smith has a follow-up appointment. John Smith can be reached at 408-555-1234.",
  "simulated_response": "Contact [PERSON_001] at [PHONE_NUMBER_001] to confirm the follow-up appointment."
}
```

Tokens are assigned in order of first appearance. Repeated exact values of the
same entity type share a token within the request. Omit `simulated_response` to
use the masked note itself as the simulated response.

The result contains `masked_text`, `policy_action`, `simulated_response`,
`restored_text`, and `unresolved_tokens`. Unknown or altered bracketed markers
stay unchanged and are listed in `unresolved_tokens`; ordinary bracketed text
is also flagged conservatively. Unbracketed or malformed markers cannot reliably
be identified as tokens and remain unchanged.

`BLOCK` returns no simulated or restored response. `ALLOW` and `MASK` both use
the masked text for the default local echo (with no detections, it is unchanged).
No outbound cloud path or audit-log storage is implemented yet.

Mappings are held only in the handler's local memory and cleared in `finally`,
including on failure or blocking. They are never returned or logged. Token
numbers can repeat across requests; restoration always uses the current
request's mapping. Clearing references is lifecycle cleanup, not secure memory
erasure. Restored responses contain the original synthetic identifiers and
are intended for the local caller only.

## Tests

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -v
```
