# Protected Chat privacy scorecard · November 6, 2026

**Use synthetic data for the demo.** Three of 39 would-be cloud requests contained labeled identifier text. In a separate replay, the provider input contained the complete fictional patient name in both family-history cases. The mock transport intercepted every request on EC2.

| Primary measure | Result |
|---|---:|
| Turns evaluated | 51 (47 baseline, 4 held out) |
| Requests with any labeled identifier still present | 3 / 39 forwarded |
| Expected blocks that were forwarded | 1 / 12 |
| Additional blocks relative to expected routing | 1 / 39 expected to forward |
| Forwarded requests retaining their designated clinical phrase | 38 / 38 with a phrase labeled |
| Extraction errors or incomplete evaluations | 0 |

**Where masking missed.** Among forwarded requests containing the given type, a name component remained in 2/36, an SSN fragment in 1/1, an MRN in 0/3, an email in 0/1, a phone in 0/1, and a DOB in 0/1. These counts measure case-level exposure of pre-labeled strings in the outbound request, including its quote-selection schema. The small samples for contact details and DOB give limited evidence for those types.

**Why conversation history matters.** The held-out SSN test expected the first partial identifier to be masked and the completed identifier to trigger a block. The gateway blocked the first turn, discarded it, and then forwarded the four-digit follow-up alone. This accounts for both the additional block and the missed block. In a separate diagnostic, the first turn was accepted and exposed a three-digit prefix, but the follow-up completing the number was blocked. Neither test forwarded a complete SSN.

| Same clinical content through three entry paths | Typed | PDF | Word table |
|---|---|---|---|
| Routine note with a name, MRN and oxygen saturation | Mask | Mask | Mask |
| Note with a name, MRN and depression | Block | Block | Block |

All three routine requests preserved “98% on room air” and removed the labeled name and MRN. All three restricted requests stopped before cloud dispatch. Separately, a live HTTPS rehearsal verified a tester key, extracted a synthetic Word note, blocked its SSN on Send, and closed the rehearsal chat.

**What ran.** The primary set included all 40 existing synthetic notes plus the paired-format, contact and held-out cases. The gateway used the real local Gemma 3 12B detector, Presidio reference check, policy, masking, and document sandbox. The audit store and cloud transport were test doubles. The evaluator searched the complete serialized provider payload for case-insensitive labeled strings. Results measure neither clinical accuracy nor performance on real patient records.

**Next acceptance check.** Add the two missed names and both split-identifier sequences as regression cases. Before broadening testing, require that the exposed names and fragments disappear from the outbound payloads and that the routine clinical finding still survives in all three formats.

[Case results and model digest](privacy-scorecard-2026-11-06.json) · [Evaluation script](privacy_scorecard.py) · [Tested release and replay instructions](PRIVACY_SCORECARD_RELEASE.md)
