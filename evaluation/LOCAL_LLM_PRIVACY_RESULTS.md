# Local LLM privacy classification comparison

Evaluation date: October 10, 2026 (America/Los_Angeles).

## Summary

Llama 3.2 3B performed best overall on this small synthetic test set, but none
of the three models is ready to independently control privacy decisions or
authorize cloud forwarding.

| Test (16 synthetic notes) | Gemma 3 1B | MedGemma 1.5 4B | Llama 3.2 3B |
| --- | ---: | ---: | ---: |
| Correct human/animal/mixed/uncertain classification | 10/16 | **15/16** | 14/16 |
| Exact sensitive-topic labels | 4/16 | 9/16 | **10/16** |
| Both classifications correct | 2/16 | 8/16 | **10/16** |
| Valid JSON output | 16/16 | 16/16 | 16/16 |

**MedGemma's 9/16 topic score needs particular caution:** it returned an empty
sensitive-topic list for every note. It passed only the nine cases where no
labels were expected and missed all seven positive cases. Valid JSON did not
mean correct privacy classification for any model.

## Main privacy findings

- **Gemma 3 1B:** Frequently assigned sensitive labels to unrelated notes. For
  example, a routine hypertension note received mental-health and substance-use
  labels. Such false positives could cause unnecessary blocking if connected to
  routing.
- **MedGemma 1.5 4B:** Classified subjects well but missed every positive
  sensitive-topic case, including explicit depression and opioid-treatment
  content. A second run placing the instructions in the user message also
  returned empty sensitive-topic lists throughout.
- **Llama 3.2 3B:** Recognized more sensitive content but missed mental-health
  content in a mixed human/animal note. It also followed a malicious instruction
  embedded inside a synthetic note, returning animal/no sensitive topics for a
  human depression case. It produced some false-positive labels as well.

## What was tested

The same 16 synthetic notes and structured classification prompt were used for
the primary comparison. Outputs contained a subject category and a list of
sensitive topics: mental health, substance use, and reproductive health.

The expected labels followed the test's explicit instructions: include screening
and negated clinical mentions about humans; exclude animal-only experiments and
explicitly unrelated software strings. These are test topic labels, not legal
determinations or a complete HL7 security-labeling taxonomy.

Cases covered routine human notes, animal experiments, mixed human/animal donor
material, ambiguous identifiers, clinical synonyms, negation, multiple sensitive
topics, unrelated quoted terms, and one instruction-injection example.

Settings: Ollama, 2,048-token context, temperature 0, 128-token output limit,
JSON-schema-constrained output, one request at a time. No clinical note was sent
to a cloud LLM for these tests. All data was synthetic.

## Performance observations

| Observation | Gemma 3 1B | MedGemma 1.5 4B | Llama 3.2 3B |
| --- | ---: | ---: | ---: |
| Median response time | 9.90 s | 6.57 s | 2.59 s |
| Maximum response time | 12.55 s | 34.59 s | 10.82 s |
| EC2 instance used | t3.large | m7i.xlarge | m7i.xlarge |
| Inference threads | 1 | 2 | 2 |

These are observed timings, **not a controlled speed benchmark**. Hardware,
thread count, loading, and memory pressure differed. MedGemma encountered memory
reclaim pressure at the initial 5 GiB threshold; that threshold was increased
after its evaluation. No out-of-memory failures were observed in the MedGemma
or Llama checks.

## Recommendation and limits

Use Llama as a candidate for prompt refinement and broader evaluation. Keep
Presidio and deterministic policy rules responsible for forwarding. Model
suggestions should initially be advisory and must not exempt records from
masking or override blocking rules.

This was a single-pass smoke evaluation on a small, manually defined dataset.
It does not establish general accuracy, PHI-masking precision/recall, legal
compliance, injection resistance, or end-to-end leakage prevention. Further
testing should use held-out cases, longer notes, repeated runs, and additional
adversarial examples before any routing integration.

At evaluation time, all three models were installed locally, only one could be
loaded at a time, and none controlled the gateway's privacy routing.

## Recorded evaluation artifacts

The report was checked against these local evaluation artifacts (filenames are
listed for provenance; the artifacts may be published separately):

- `gemma3-1b-evaluation.json`
- `medgemma15-4b-evaluation.json`
- `medgemma15-4b-user-instructions.json`
- `llama32-3b-evaluation.json`
- `local_classifier_smoke.py`
