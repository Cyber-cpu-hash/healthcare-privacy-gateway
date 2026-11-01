# Draft gateway security assessment profile

FHIR R4 4.0.1 / FHIR DS4P STU1 1.0.0; local profile version 1.0.0.

These artifacts describe a metadata-only whole-note assessment. Standard HL7
confidentiality codes N/R/V are combined with explicitly local sensitivity terms.
Labels include the policy basis, classifier identifier and versioned policy
artifact reference. Canonicals and policy URLs are logical identifiers, not yet
published REST endpoints. The POC does not accept arbitrary inbound FHIR resources.

The profile and two examples were checked with official HL7 FHIR Validator 7.0.1:

```powershell
java -jar validator_cli.jar fhir/example-restricted.json fhir/example-sensitive.json fhir/gateway-security-assessment.json -version 4.0.1 -ig 'hl7.fhir.uv.security-label-ds4p#1.0.0' -ig fhir -tx n/a -output validation.json
```

Inspect OperationOutcome errors, not just the process exit code. The validated
examples/profile have no errors or warnings. Upstream DS4P references a retired
privacy-law value set, reported as information for the sensitive example.
The validator was also tested with a missing-label negative control; it rejected
the missing required confidentiality slice. See the sanitized validation report
in `evaluation/HCS_DS4P_VALIDATION_2026-10-31.json`.

The profile is draft and specific to this project. Passing structural validation
does not establish classification accuracy, de-identification or authorization.
