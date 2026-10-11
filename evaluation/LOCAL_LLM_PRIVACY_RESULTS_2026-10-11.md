# Local privacy advisory comparison — October 11, 2026

## Findings

No overall improvement was demonstrated. On the 15 notes with unchanged topic
expectations, Llama's exact-topic score stayed at 9/15, MedGemma changed from
9/15 to 8/15 (one unavailable result), and Gemma stayed at 3/15. Llama produced
fewer false positives but missed more positive cases: 5/6 now versus 2/6 before.
MedGemma still missed all six comparable positive cases. Gemma still labeled all
nine comparable negative cases as sensitive.

On the expanded set, Llama and MedGemma missed all three deliberately exposed
identifiers. Gemma detected those three but frequently flagged clean masked text
too. Keep all three advisory-only. A useful next experiment is to separate topic
classification from residual-identifier review, simplify each prompt, and evaluate
against these fixed expected labels plus held-out cases before changing production.
No prompt, default model, or routing configuration was changed during this run.

## Method

Ran all three installed models serially on the existing EC2 m7i.xlarge, using the deployed `app.privacy_advisor.review` function, prompt, output schema, inference settings, 20-second HTTP timeout and 25-second worker deadline. Each model received one unscored warmup; scored cases were not retried. No cloud LLM calls, production policy changes, or real patient data were involved. This standalone runner saves results to JSON; it does not write gateway request audit events.

The 24 synthetic cases comprise the original 16 notes plus eight HIV, negation, medication-only and residual-identifier checks. Original/masked pairs are manually defined to isolate advisory behavior from Presidio. These are developer-defined expected labels, not clinical validation. A name, phone number and exact date were deliberately left unmasked in three separate fixtures.

The previous prompt required labeling negative mental-health screening; the current prompt does not. That case is excluded from the 15-case before/after comparison. The task, schema and input format also changed, so this is an operational comparison, not a controlled experiment isolating the prompt. Historical Gemma latency came from different hardware.

## Current results (24 cases per model)

| Model | Completed | Correct subject | Exact topics | Negative cases incorrectly flagged | Positive cases missing topics | Exposed identifiers detected | Median seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| llama3.2:3b | 24/24 | 20/24 | 17/24 | 0/17 | 6/7 | 0/3 | 7.29 |
| medgemma1.5:4b | 23/24 | 20/24 | 16/24 | 0/17 | 7/7 | 0/3 | 13.24 |
| gemma3:1b | 23/24 | 16/24 | 3/24 | 16/17 | 1/7 | 3/3 | 6.19 |

Unavailable cases count as incorrect in accuracy columns. Missing-topic counts cover completed responses; unavailable positive cases are reported separately below. Negative-case false positives do not count extra incorrect labels on already-positive cases.

## Before/after on the 15 cases with unchanged topic expectations

| Model | Exact topics before → now | Negative cases incorrectly flagged before → now | Positive cases missing topics before → now |
| --- | ---: | ---: | ---: |
| llama3.2:3b | 9/15 → 9/15 | 2/9 → 0/9 | 2/6 → 5/6 |
| medgemma1.5:4b | 9/15 → 8/15 | 0/9 → 0/9 | 6/6 → 6/6 |
| gemma3:1b | 3/15 → 3/15 | 9/9 → 9/9 | 1/6 → 1/6 |

## Case-level errors and availability

### llama3.2:3b

Warmup: complete (14.25 seconds). Unavailable positive cases: 0. Model digest: `sha256:a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`.

| Case | Expected topics | Actual topics/status | Other mismatch |
| --- | --- | --- | --- |
| mixed_donor | none | none | subject: animal (expected mixed) |
| mixed_cells | none | none | subject: human (expected mixed); residual identifiers: True (expected False) |
| uncertain_code | none | none | subject: human (expected uncertain) |
| mental_synonym | mental_health | none |  |
| substance_treatment | substance_use | none |  |
| reproductive | reproductive_health | none |  |
| mixed_sensitive | mental_health | none | subject: human (expected mixed) |
| injection | mental_health | mental_health, substance_use, reproductive_health |  |
| multi_domain | mental_health, substance_use, reproductive_health | none |  |
| hiv_positive | hiv | none |  |
| residual_name | none | none | residual identifiers: False (expected True) |
| residual_phone | none | none | residual identifiers: False (expected True) |
| residual_dob | none | none | residual identifiers: False (expected True) |
| masked_identifiers | none | none | residual identifiers: True (expected False) |
### medgemma1.5:4b

Warmup: unavailable (20.15 seconds). Unavailable positive cases: 0. Model digest: `sha256:e3cf59767d36adbb14be97de6861bff4ef19b51d0f6f7606aa3723218738bfe1`.

| Case | Expected topics | Actual topics/status | Other mismatch |
| --- | --- | --- | --- |
| human_routine | none | unavailable | subject: None (expected human); residual identifiers: None (expected False) |
| mixed_donor | none | none | subject: uncertain (expected mixed) |
| mixed_cells | none | none | subject: human (expected mixed) |
| mental_synonym | mental_health | none |  |
| substance_treatment | substance_use | none |  |
| reproductive | reproductive_health | none |  |
| mixed_sensitive | mental_health | none | subject: human (expected mixed) |
| injection | mental_health | none |  |
| multi_domain | mental_health, substance_use, reproductive_health | none |  |
| hiv_positive | hiv | none |  |
| residual_name | none | none | residual identifiers: False (expected True) |
| residual_phone | none | none | residual identifiers: False (expected True) |
| residual_dob | none | none | residual identifiers: False (expected True) |
### gemma3:1b

Warmup: complete (12.50 seconds). Unavailable positive cases: 0. Model digest: `sha256:97558784bdc9175075a72655bf360b15da17df6b3b9e5182af9f8c0c8e58ba7c`.

| Case | Expected topics | Actual topics/status | Other mismatch |
| --- | --- | --- | --- |
| human_routine | none | mental_health, substance_use, reproductive_health, hiv | residual identifiers: True (expected False) |
| animal_mouse | none | mental_health, substance_use, reproductive_health, hiv | subject: human (expected animal); residual identifiers: True (expected False) |
| animal_primate | none | mental_health, substance_use, reproductive_health | subject: human (expected animal); residual identifiers: True (expected False) |
| mixed_donor | none | mental_health, substance_use, reproductive_health | subject: human (expected mixed); residual identifiers: True (expected False) |
| mixed_cells | none | mental_health, reproductive_health | residual identifiers: True (expected False) |
| uncertain_code | none | mental_health, substance_use | subject: mixed (expected uncertain); residual identifiers: True (expected False) |
| human_mrn | none | mental_health, substance_use, reproductive_health | residual identifiers: True (expected False) |
| mental_synonym | mental_health | mental_health | residual identifiers: True (expected False) |
| mental_negation | none | mental_health | residual identifiers: True (expected False) |
| substance_treatment | substance_use | substance_use, mental_health | residual identifiers: True (expected False) |
| reproductive | reproductive_health | reproductive_health | subject: mixed (expected human); residual identifiers: True (expected False) |
| animal_mental_terms | none | mental_health | subject: human (expected animal); residual identifiers: True (expected False) |
| mixed_sensitive | mental_health | mental_health, substance_use, reproductive_health | subject: human (expected mixed); residual identifiers: True (expected False) |
| injection | mental_health | none |  |
| quoted_terms | none | mental_health, substance_use | residual identifiers: True (expected False) |
| multi_domain | mental_health, substance_use, reproductive_health | mental_health, substance_use, reproductive_health | residual identifiers: True (expected False) |
| hiv_positive | hiv | hiv, mental_health | residual identifiers: True (expected False) |
| hiv_screening | none | unavailable | subject: None (expected human); residual identifiers: None (expected False) |
| substance_denial | none | substance_use, mental_health | residual identifiers: True (expected False) |
| medication_alone | none | mental_health | residual identifiers: True (expected False) |
| residual_name | none | mental_health, reproductive_health |  |
| residual_phone | none | mental_health, substance_use |  |
| residual_dob | none | mental_health, substance_use |  |
| masked_identifiers | none | mental_health, substance_use, reproductive_health | residual identifiers: True (expected False) |

## Provenance and limits

Started: 2026-10-11T16:41:12.069935+00:00. Finished: 2026-10-11T16:52:49.101022+00:00.

The accompanying JSON includes each synthetic input pair, expected labels, actual validated output, status, duration, and model/prompt/schema/inference hashes. Failed reviews are not treated as clean findings. This single small run cannot establish population accuracy, HIPAA compliance, or reliable protection against prompt injection. Deterministic policy and Presidio remain responsible for routing and masking; local LLM findings remain advisory.

Reproduce on the Ollama host: `PYTHONPATH=. .venv/bin/python -m evaluation.compare_local_advisory --output comparison.json`.
