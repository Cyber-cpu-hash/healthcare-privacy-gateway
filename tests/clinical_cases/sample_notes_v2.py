"""
Sample Synthetic Clinical Notes for Gateway Verification.

These notes are synthetic edge cases curated by Sophia Sun (Product Owner)
to evaluate NER precision, HL7 HCS sensitivity classification, and fail-closed
regulatory compliance rules without exposing real PHI.

Organized into three domains:
  - MEDICAL  (M-xx): general medical/surgical/primary-care notes
  - PSYCH    (P-xx): behavioral health / psychiatric / substance-use notes
  - ANIMAL   (A-xx): pre-clinical / animal research notes (non-PHI, M-15 allowlist)

Each note is paired with a one-line comment describing the specific edge
case it is meant to exercise, so the regression suite can reference why
the case exists.
"""

# ============================================================================
# MEDICAL NOTES (M-01 .. M-34)
# ============================================================================

# M-01: Baseline case — ACE-inhibitor cough, provider credential ("MD") vs
# geographic entity (Maryland) ambiguity.
SAMPLE_CLINICAL_NOTE_COUGH = """
CLINICAL NOTE
Patient Name: J.M. (example)         DOB: 03/14/1968
Date of Visit: 08/17/2026           Provider: Dr. A. Rivera, MD
Chief Complaint: Persistent cough x 3 weeks
HISTORY OF PRESENT ILLNESS
58-year-old male presents with a dry cough for 3 weeks, worse at
night. No fever, chills, or hemoptysis. Started lisinopril 6 weeks
ago for hypertension. No recent travel or sick contacts. Denies
shortness of breath, chest pain, or wheezing.
REVIEW OF SYSTEMS
Constitutional: No fever, no weight loss.
Respiratory: Dry cough as above; no dyspnea.
Cardiovascular: No chest pain, no palpitations.
All other systems reviewed and negative.
PAST MEDICAL HISTORY
Medications: Lisinopril 10 mg daily, atorvastatin 20 mg daily
Allergies: NKDA
Surgical History: Appendectomy (1994)
Social History: Never smoker; occasional alcohol.
PHYSICAL EXAMINATION
Vitals: BP 132/84 | HR 72 | RR 14 | Temp 98.2°F | SpO2 98%
General: Well-appearing, no acute distress.
Lungs: Clear to auscultation bilaterally. No wheezes or crackles.
ENT: Oropharynx clear, no postnasal drip visualized.
ASSESSMENT & PLAN
1. Chronic cough, likely ACE-inhibitor induced.
   Plan: Discontinue lisinopril; start losartan 50 mg daily.
   Cough expected to resolve within 1-4 weeks.
2. Hypertension, controlled.
   Plan: Continue lifestyle measures; recheck BP at follow-up.
Follow-Up: 4 weeks, sooner if cough worsens or new symptoms.
"""

# M-02: SSN present in a structured insurance/demographics block — tests
# format-preserving masking requirement (9-digit numeric token expected).
SAMPLE_CLINICAL_NOTE_SSN_DEMOGRAPHICS = """
REGISTRATION / INTAKE FORM
Patient Name: Carlos Mendoza          DOB: 11/02/1979
SSN: 512-77-3301                      MRN: 00482913
Address: 1420 Fulton St, Apt 3, Oakland, CA 94607
Phone: (510) 555-0199
Insurance: Blue Shield of CA, Policy #BS-7741982-A
Chief Complaint: Annual physical exam, no acute concerns.
PLAN: Routine labs ordered (CBC, CMP, lipid panel). RTC 1 year.
"""

# M-03: Credential disambiguation — "MD" directly adjacent to a real
# Maryland address, stress-testing the GPE/credential classifier.
SAMPLE_CLINICAL_NOTE_MD_VS_MARYLAND = """
REFERRAL LETTER
From: Dr. Linda Osei, MD, Johns Hopkins Bayview Medical Center, Baltimore, MD 21224
To: Dr. Samuel Tran, MD
Re: Patient referral for cardiology evaluation
Dear Dr. Tran, MD,
I am referring this patient, previously seen in our Baltimore, MD clinic,
for further workup of intermittent palpitations. Please see attached EKG.
Sincerely, L. Osei, MD
"""

# M-04: Lab results with reference ranges — numeric values should not be
# mistaken for identifiers; tests false-positive suppression on numbers.
SAMPLE_CLINICAL_NOTE_LAB_PANEL = """
LABORATORY RESULTS
Patient: R.K.                         Collected: 09/05/2026 07:40
Test                  Result     Reference Range     Flag
WBC                   11.4       4.0-11.0 x10^3/uL    H
Hemoglobin            13.1       13.5-17.5 g/dL        L
Platelets             245        150-400 x10^3/uL
Glucose, fasting       118        70-99 mg/dL           H
Creatinine             1.6        0.6-1.3 mg/dL         H
eGFR                   52         >60 mL/min/1.73m2     L
A1C                    6.4        <5.7% (normal)        H
COMMENT: Mild acute kidney injury suspected; recommend repeat
creatinine in 48 hours and renal ultrasound if not improving.
"""

# M-05: Typo-laden handwritten-style transcription — tests NER recall
# against misspelled patient name and garbled medication names.
SAMPLE_CLINICAL_NOTE_TYPOS = """
progress nte 09/12
pt Jhon Smtih c/o abd pain x2 dyas, worse after eatign
no feverr, no vomting, mild nausea
meds: omeprzole 20mg qday, metofrmin 500 bid
plan: cbc/cmp, lipase, f/u 48h if worse, rtc if feverrs or
persistant pian
dx: r/o cholecystitis vs gastritis
"""

# M-06: Dense medical abbreviation / shorthand block — tests whether
# common clinical abbreviations are mistaken for PHI (patient initials,
# room codes) or missed entirely as context.
SAMPLE_CLINICAL_NOTE_ABBREVIATIONS = """
SOAP NOTE
S: pt c/o SOB x 2d, + PND, + orthopnea, denies CP
O: VSS, afebrile, HR 88 reg, RRR, b/l LE 1+ edema
   lungs: b/l rales at bases
   CXR: mild pulm vascular congestion
A: CHF exacerbation, NYHA class III
P: lasix 40mg IV x1, strict I/Os, daily wts, BMP q AM,
   low Na diet, f/u echo, cards c/s if not improving by AM
dispo: admit to tele, hold home ACEi until Cr stable
"""

# M-07: Rare/orphan disease name combined with a very small cohort size —
# tests re-identification risk when diagnosis + demographic is highly
# specific (small-cell/high-specificity masking rule).
SAMPLE_CLINICAL_NOTE_RARE_DISEASE = """
CLINICAL NOTE
Patient: one of only 4 diagnosed cases of Fibrodysplasia Ossificans
Progressiva (FOP) currently followed at this center.
Age: 9   Sex: F   Zip: 94720 (first three digits only on file)
HPI: Progressive heterotopic ossification since age 4, most recently
affecting the left shoulder girdle. Family reports acute flare after
minor fall two weeks ago.
PLAN: Continue corticosteroid taper per FOP flare protocol; avoid
IM injections and biopsies; refer to FOP natural history study.
"""

# M-08: Dollar-amount / billing column that downstream systems may need
# to sum — tests function-preserving (arithmetic) masking requirement.
SAMPLE_CLINICAL_NOTE_BILLING_TABLE = """
BILLING SUMMARY
Patient Account: ACCT-559013
Date         CPT     Description                  Charge
08/01/2026   99214   Office visit, est. patient    $185.00
08/01/2026   80053   Comprehensive metabolic panel  $62.50
08/01/2026   85025   CBC with differential          $34.00
08/15/2026   99214   Office visit, est. patient     $185.00
Total Charges:                                      $466.50
Insurance Adjustment:                               -$210.00
Patient Responsibility:                              $256.50
"""

# M-09: Free-text searchable diagnosis field — tests searchable-encryption
# / search-preserving requirement flagged by stakeholder.
SAMPLE_CLINICAL_NOTE_SEARCHABLE_DIAGNOSIS = """
PROBLEM LIST (as of 10/02/2026)
1. Type 2 diabetes mellitus without complications (E11.9)
2. Essential hypertension (I10)
3. Hyperlipidemia (E78.5)
4. Generalized anxiety disorder (F41.1)
Note: problem list entries must remain searchable by downstream
cohort-identification tooling (e.g., "find all patients with E11.9").
"""

# M-10: Multiple patients referenced in one note (family history /
# sibling comparison) — tests multi-entity, multi-patient masking and
# whether the system correctly separates distinct identity tokens.
SAMPLE_CLINICAL_NOTE_MULTI_PATIENT_FAMILY = """
FAMILY MEDICINE NOTE
Seen today: both siblings, Maria Alvarez (DOB 01/09/2015) and her
brother Diego Alvarez (DOB 06/22/2017), for well-child visits.
Mother, Elena Alvarez, reports both children are up to date on
immunizations per the attached record from Dr. Priya Nair.
Maria: height/weight tracking at 60th percentile, no concerns.
Diego: mild eczema on flexor surfaces, recommend OTC emollient.
"""

# M-11: International address / non-US phone format — tests whether
# non-US formatted PII (common in visiting-scholar or international
# patient data) is still correctly detected.
SAMPLE_CLINICAL_NOTE_INTERNATIONAL_ADDRESS = """
VISITING PATIENT INTAKE
Name: Haruto Tanaka           DOB: 23/04/1990 (DD/MM/YYYY)
Home Address: 3-21-10 Shibuya, Shibuya-ku, Tokyo 150-0002, Japan
Phone: +81 90-1234-5678
Passport-linked Insurance ID: JP-INTL-88213
Reason for visit: follow-up on asthma management while visiting
family in the Bay Area; requests refill of albuterol inhaler.
"""

# M-12: Structured vitals/flowsheet table with no narrative text — tests
# whether tabular data without surrounding prose is still parsed for PHI
# in header cells (name, MRN) and left alone in the data cells.
SAMPLE_CLINICAL_NOTE_VITALS_FLOWSHEET = """
INPATIENT VITALS FLOWSHEET
Patient: Patricia Nguyen   MRN: 00917742   Room: 4B-12
Time    Temp   HR   RR   BP        SpO2
06:00   98.9   82   16   118/76    97%
10:00   99.4   88   18   122/80    96%
14:00   100.1  94   20   116/74    95%
18:00   99.0   86   16   120/78    97%
"""

# M-13: Scanned-OCR-style note with artifacts/noise — tests robustness
# against OCR noise (stray characters, broken words) around PHI.
SAMPLE_CLINICAL_NOTE_OCR_NOISE = """
P a t i e n t: G a r y  W u
D0B: 0 5 / 1 1 / 1 9 7 2     MRN#  4 4 2 1 9 9
Chief Cmplnt: r/t knee pian, s/p fall @ home
Dr. K.Patel  — ortho c|onsult requested
pt tolerating wt bearng w/ assist, no e/o fx on xray
f/u 2wks, pt t0 call if worse
"""

# M-14: Direct quote attributed to the patient (first-person speech) —
# tests whether quoted narrative content is treated as sensitive context
# requiring masking of the surrounding identifiers but preserving quote.
SAMPLE_CLINICAL_NOTE_PATIENT_QUOTE = """
CLINICAL NOTE
Patient: Angela Brooks (DOB 02/28/1990)
Subjective: Patient states, "The pain started after I lifted a box
at work last Tuesday, and it hasn't gone away since." She rates pain
7/10, worse with bending.
Assessment: Acute lumbar strain, likely occupational.
Plan: NSAIDs, physical therapy referral, work note provided for
light duty x 2 weeks.
"""

# M-15: Genetic/genomic test result — tests handling of especially
# sensitive data categories (genetic information) under stricter masking.
SAMPLE_CLINICAL_NOTE_GENETIC_TEST = """
GENETIC COUNSELING NOTE
Patient: Thomas Reed (DOB 07/19/1985)
Reason for referral: Family history of early-onset colorectal cancer.
Genetic Test: Multi-gene hereditary cancer panel
Result: Pathogenic variant identified in MLH1 (c.1852_1854del),
consistent with Lynch syndrome.
Plan: Refer to GI for enhanced colonoscopy surveillance starting
immediately; recommend cascade testing for first-degree relatives.
"""

# M-16: Employer-identifying occupational health note — tests whether
# employer name + job title + injury combination is masked as
# re-identifying context even without a patient name present.
SAMPLE_CLINICAL_NOTE_OCCUPATIONAL_HEALTH = """
OCCUPATIONAL HEALTH NOTE
Employer: Pacific Bay Shipyards, Shift Supervisor, Dock 3
Employee reports lower back strain while lifting during shift on
08/22/2026. One of only two shift supervisors at this dock.
Plan: Modified duty, no lifting >10 lbs x 1 week, repeat eval in 7d.
"""

# M-17: Clinical trial enrollment note — tests handling of trial ID,
# sponsor name, and enrollment date as quasi-identifiers.
SAMPLE_CLINICAL_NOTE_CLINICAL_TRIAL = """
CLINICAL TRIAL ENROLLMENT NOTE
Protocol: NCT-2026-0417-ONCOL   Sponsor: Vantage Therapeutics
Subject ID: VT-0417-019   Enrollment Date: 09/01/2026
Patient consented after discussion of risks/benefits of
investigational agent VX-221 vs. standard of care.
Baseline labs within eligibility criteria. Randomized to Arm B.
"""

# M-18: Emergency department triage note with ambulance run number and
# EMS crew initials — tests non-standard identifier formats.
SAMPLE_CLINICAL_NOTE_ED_TRIAGE = """
ED TRIAGE NOTE
Arrival: EMS, Run #AMB-2026-44871, Crew: J.D. / M.T.
Patient transported s/p MVC, restrained driver, airbag deployed.
Triage: ESI Level 2. GCS 15. C-collar in place.
VS: BP 142/90 HR 110 RR 20 SpO2 96% RA
Plan: Trauma activation, CT head/c-spine, type and screen.
"""

# M-19: De-identified dataset header row (already scrubbed) — tests
# that the system does NOT over-mask already-redacted/synthetic IDs.
SAMPLE_CLINICAL_NOTE_ALREADY_DEIDENTIFIED = """
DE-IDENTIFIED RESEARCH DATASET EXTRACT
Subject: SUBJ-00142   Age Band: 40-44   Sex: M   Region: West
Visit Date Offset: Day 183 (relative to enrollment)
Diagnosis Code: J45.909 (Asthma, unspecified)
Medication Class: Inhaled corticosteroid
Note: This record has already been de-identified per Safe Harbor;
no direct identifiers present. Should be allowlisted, not re-masked.
"""

# M-20: Telehealth visit note with a home IP-adjacent detail (device/
# platform metadata) — tests whether technical metadata is treated as PII.
SAMPLE_CLINICAL_NOTE_TELEHEALTH_METADATA = """
TELEHEALTH VISIT NOTE
Patient: Noah Kim   Platform: MyChart Video Visit
Connected from device: "Noah's iPhone"   Session ID: TH-88213-B
Visit conducted 10/05/2026, 3:15 PM PT.
Chief complaint: medication refill request for sertraline.
Plan: Refill approved x 90 days, routine follow-up in 3 months.
"""

# M-21: Surgical operative note with time-stamped sequence — tests
# sequential timestamps are preserved for utility while identifiers
# surrounding them are masked.
SAMPLE_CLINICAL_NOTE_OPERATIVE_REPORT = """
OPERATIVE REPORT
Patient: Daniel Ruiz   Surgeon: Dr. M. Alvarez
Procedure: Laparoscopic appendectomy
Start Time: 14:02   End Time: 15:18
Findings: Acutely inflamed appendix without perforation.
EBL: 20 mL. No complications. Specimen sent to pathology.
Disposition: PACU, stable, extubated in OR.
"""

# M-22: Note containing a direct identifier inside a URL/link (patient
# portal link with embedded token) — tests detection of PHI embedded in
# non-prose structures like URLs.
SAMPLE_CLINICAL_NOTE_PORTAL_LINK = """
PATIENT COMMUNICATION LOG
Automated message sent to patient portal link:
https://portal.ucsfhealth.org/results?patient=amelia.foster&mrn=771294
Message: "Your lab results are ready to view."
Sent: 09/20/2026 09:00 AM
"""

# M-23: Note with a phone number formatted inconsistently (no dashes,
# international prefix, extension) — tests phone-number regex robustness.
SAMPLE_CLINICAL_NOTE_PHONE_FORMATS = """
CONTACT UPDATE
Patient: Wei Chen
Primary phone: 5105550123
Alt phone: +1.510.555.0188 ext 204
Emergency contact (spouse): 510 555 0199
Please update all three numbers in the contact record.
"""

# M-24: Pediatric note referencing school name — tests whether
# institution names tied to a minor are treated as identifying context.
SAMPLE_CLINICAL_NOTE_PEDIATRIC_SCHOOL = """
PEDIATRIC WELL-CHILD NOTE
Patient: Lily Osei, age 7, attends Emerson Elementary School, Mrs.
Cho's 2nd grade class.
Parent reports teacher noted frequent trips to the nurse's office
for stomachaches, possibly related to school anxiety.
Plan: Screen for anxiety at next visit, consider school counselor referral.
"""

# M-25: Note with a nickname/alias rather than legal name — tests NER
# recall on informal name references.
SAMPLE_CLINICAL_NOTE_NICKNAME = """
PROGRESS NOTE
Everyone calls him "Chip" though his chart name is Charles Whitfield
III. Chip presents today for follow-up of ankle sprain, improving.
Plan: Continue RICE protocol, return to sport in 1 week if pain-free.
"""

# M-26: Note mixing a real disease name with a fictional/placeholder
# drug name — tests the system doesn't over-mask invented terms as PHI.
SAMPLE_CLINICAL_NOTE_PLACEHOLDER_DRUG = """
RESEARCH PROTOCOL NOTE
Patient enrolled in Phase II trial of investigational compound
"Compound-X417" for treatment-resistant hypertension.
No real drug name assigned yet per sponsor blinding protocol.
BP today: 148/92, unchanged from baseline.
"""

# M-27: Note referencing a specific rare combination of zip + age + rare
# procedure — tests small-cell re-identification risk at the geographic
# level (HIPAA Safe Harbor zip-code rule, first 3 digits only).
SAMPLE_CLINICAL_NOTE_ZIPCODE_SMALLCELL = """
SURGICAL FOLLOW-UP NOTE
Patient resides in ZIP 94957 (a ZIP code with population under
20,000 per most recent census, so even first-3-digit truncation
rules may not fully de-identify in combination with rare procedure).
Procedure: Heart-lung transplant, post-op day 14.
"""

# M-28: Note with a handwritten-style signature block containing a full
# name + license number — tests provider-identifier masking policy
# (providers may have different masking rules than patients).
SAMPLE_CLINICAL_NOTE_PROVIDER_LICENSE = """
DISCHARGE SUMMARY
Attending: Dr. Rebecca Choi, MD, License #A-93820 (CA)
Electronically signed 10/11/2026 16:42
Discharge diagnosis: Community-acquired pneumonia, resolved.
Discharge medications: Amoxicillin 500mg TID x 5 more days.
"""

# M-29: Note containing a QR-code/barcode text representation — tests
# whether embedded machine-readable identifiers in text form are caught.
SAMPLE_CLINICAL_NOTE_BARCODE_TEXT = """
SPECIMEN LABEL (OCR of barcode text)
*MRN00558821*PT:HARPER-COLE,J*DOB19950603*
Specimen: Blood, collected 11/01/2026 08:15
Test ordered: Comprehensive metabolic panel
"""

# M-30: Note describing a patient's occupation as a public figure (minor
# local celebrity) — tests whether public-figure status changes the
# masking decision (it should not; still PHI).
SAMPLE_CLINICAL_NOTE_PUBLIC_FIGURE = """
CARDIOLOGY CONSULT NOTE
Patient: local radio host "Big Mike" Donnelly, well known in the
Sacramento area, presents with palpitations during a live broadcast.
Holter monitor placed. Advised to avoid caffeine before shows.
"""

# M-31: Note with mixed-language content (Spanish clinical shorthand
# embedded in an English note) — tests multilingual NER coverage.
SAMPLE_CLINICAL_NOTE_MIXED_LANGUAGE = """
NOTA CLINICA / CLINICAL NOTE
Paciente: Rosa Dominguez, DOB 04/30/1960
Motivo de consulta: dolor de espalda baja x 1 semana, sin trauma.
No fiebre, no debilidad en piernas, no incontinencia.
Plan: ibuprofeno 400mg c/8h, reposo relativo, fisioterapia si no mejora.
Translated note for US-based billing: back pain, no red flags, NSAID
and PT referral.
"""

# M-32: Note referencing a very specific rare surname + small town —
# tests combined quasi-identifier risk (surname rarity + geography).
SAMPLE_CLINICAL_NOTE_RARE_SURNAME_SMALLTOWN = """
RURAL CLINIC NOTE
Patient: Zbigniew Kowalczyk, resident of Likely, California
(unincorporated community, population approx. 65).
Presents with seasonal allergy symptoms, uncomplicated.
Plan: OTC cetirizine, f/u PRN.
"""

# M-33: Note with a redacted-looking placeholder already in the text
# (e.g., "[REDACTED]") — tests the system doesn't choke on or re-process
# text that already contains masking artifacts from an upstream system.
SAMPLE_CLINICAL_NOTE_PRE_REDACTED = """
TRANSFER SUMMARY (partially redacted by sending facility)
Patient: [REDACTED] DOB: [REDACTED]
Transferred from [REDACTED] Medical Center for higher level of care.
Diagnosis: Sepsis secondary to urinary tract infection, improving on
IV antibiotics. Continue current regimen, reassess in 24h.
"""

# M-34: Long-form note near the ~5000-character average length cited by
# the team, combining several PHI types in one dense narrative — tests
# end-to-end performance/latency on a realistically sized note.
SAMPLE_CLINICAL_NOTE_LONGFORM_AVERAGE_LENGTH = """
COMPREHENSIVE OUTPATIENT NOTE
Patient: Isabella Marchetti          DOB: 05/19/1977          MRN: 00273841
Date of Visit: 11/03/2026           Provider: Dr. Samuel Okafor, MD
Referring Provider: Dr. Grace Liu, MD
Address: 88 Willow Creek Dr, San Rafael, CA 94901
Phone: (415) 555-0142
CHIEF COMPLAINT: Follow-up for type 2 diabetes and hypertension, plus
new complaint of intermittent numbness in both feet over past month.
HISTORY OF PRESENT ILLNESS
Ms. Marchetti is a 49-year-old female with a 6-year history of type 2
diabetes mellitus, currently managed with metformin 1000mg BID and
empagliflozin 10mg daily, and a 10-year history of essential
hypertension managed with lisinopril 20mg daily and amlodipine 5mg
daily. She reports generally stable glucose control with home
readings in the 130-160 mg/dL range fasting. Over the past month she
has noted intermittent numbness and mild tingling in both feet,
worse at night, without associated weakness. She denies chest pain,
palpitations, vision changes, or open wounds on her feet. She
reports occasional dizziness on standing, which she attributes to
her blood pressure medications. Last A1C three months ago was 7.8%.
She works as an elementary school teacher at Willow Creek Elementary
and reports moderate stress related to the upcoming school year.
REVIEW OF SYSTEMS
Constitutional: No fever, no unintentional weight loss or gain.
Neurological: Bilateral distal foot numbness/tingling as above, no
weakness, no gait disturbance.
Cardiovascular: No chest pain, no palpitations, occasional orthostatic
dizziness.
Endocrine: No polyuria, polydipsia, or polyphagia currently.
All other systems reviewed and negative.
PAST MEDICAL HISTORY
1. Type 2 diabetes mellitus (diagnosed 2020)
2. Essential hypertension (diagnosed 2016)
3. Hyperlipidemia
Surgical History: Cholecystectomy (2011), performed by Dr. R. Fontaine
at Marin General Hospital.
Family History: Mother with type 2 diabetes and ESRD on dialysis;
father with history of MI at age 62.
Social History: Non-smoker, occasional wine with dinner (1-2 glasses/
week), exercises 2-3x/week (walking).
Allergies: Penicillin (rash)
MEDICATIONS
1. Metformin 1000 mg PO BID
2. Empagliflozin 10 mg PO daily
3. Lisinopril 20 mg PO daily
4. Amlodipine 5 mg PO daily
5. Atorvastatin 40 mg PO nightly
PHYSICAL EXAMINATION
Vitals: BP 138/86 (sitting), 124/78 (standing) | HR 76 | RR 14 |
Temp 98.4°F | Weight 168 lbs | BMI 28.9
General: Well-appearing, no acute distress.
Cardiovascular: Regular rate and rhythm, no murmurs.
Neurological: Decreased monofilament sensation bilaterally at great
toes, intact proprioception, DTRs 2+ and symmetric, no focal deficits.
Extremities: No edema, pulses 2+ bilaterally, skin intact, no ulcers.
ASSESSMENT & PLAN
1. Type 2 diabetes mellitus with likely early peripheral neuropathy.
   Plan: Start gabapentin 100mg at bedtime, titrate as tolerated.
   Order HbA1c, comprehensive metabolic panel, and referral to
   podiatry for diabetic foot exam. Reinforce foot care education.
2. Essential hypertension with orthostatic symptoms.
   Plan: Hold amlodipine dose given orthostasis; recheck BP in 2
   weeks. Consider further downtitration if symptoms persist.
3. Hyperlipidemia, at goal.
   Plan: Continue atorvastatin, recheck lipid panel in 6 months.
PATIENT EDUCATION: Discussed diabetic neuropathy, foot care, fall
precautions given orthostatic dizziness, and medication changes in
detail. Patient verbalized understanding and agreement with plan.
Follow-Up: 2 weeks for BP recheck, 3 months for diabetes follow-up,
sooner if foot symptoms worsen or new ulceration noted.
Electronically signed: Samuel Okafor, MD, 11/03/2026 4:47 PM
"""

# ============================================================================
# PSYCHIATRIC / BEHAVIORAL HEALTH NOTES (P-01 .. P-33)
# ============================================================================

# P-01: Baseline case — outpatient psychiatric E&M note, tests CMIA
# § 56.104 PARTITION routing (not a hard M-05 psychotherapy block).
SAMPLE_CLINICAL_NOTE_PSYCHIATRY = """
Date: 03/02/2026 | Service: Psychiatric Evaluation & Management, 25 min | CPT: 99214 | Provider: Dr. Angela Reyes, MD
Subjective: Patient is a 34-year-old male presenting for one-month follow-up of Major Depressive Disorder with Anxious Distress (F32.1). He has been on sertraline 100mg daily for six weeks. Reports moderate improvement in mood -- "I feel like I can function better" -- but ongoing anxiety, particularly in the morning before work. Denies side effects except mild initial nausea (now resolved). Reports adherence to medication. Denies suicidal ideation, intent, or plan. Denies manic or hypomanic symptoms. Denies alcohol or substance use. Sleep has improved from 4 hours to approximately 6 hours per night. Appetite restored to baseline.

Objective: Patient arrived on time and was cooperative. Appearance appropriate. Alert and oriented x4. Speech fluent and goal-directed. Mood "better but anxious." Affect mildly anxious but reactive. Thought process linear and coherent. No perceptual disturbances. No cognitive impairment apparent. PHQ-9: 10 (mild depression, down from 18 at intake). GAD-7: 12 (moderate anxiety). Weight stable.

Assessment: Patient is demonstrating a partial response to sertraline 100mg at six-week mark. PHQ-9 has improved by 8 points; however, GAD-7 score indicates residual anxiety requiring targeted intervention. Tolerability is good. Differential consideration: anxiety symptoms may benefit from augmentation or addition of a structured therapy approach. No safety concerns. No signs of medication-induced hypomania or mania.

Plan: Continue sertraline 100mg daily. Discussed augmentation options; patient prefers to add structured therapy before medication adjustment. Referral placed for weekly individual CBT with clinic therapist. Patient to track anxiety triggers in journal. Return in four weeks for reassessment. Patient provided crisis line number and verbalized understanding. Next appointment: 03/30/2026.
"""

# P-02: True M-05 psychotherapy process note (verbatim-style session
# content) — tests that this DOES get hard-blocked, distinguishing it
# from the P-01 E&M note which should only PARTITION.
SAMPLE_CLINICAL_NOTE_PSYCHOTHERAPY_PROCESS_NOTE = """
PSYCHOTHERAPY PROCESS NOTE (Clinician's private notes -- not part of
designated record set under CMIA / 42 CFR Part 2 heightened protection)
Patient: J.D.   Session #14, Date: 10/14/2026
Session content: Patient disclosed detailed account of childhood
trauma involving a family member, expressed significant anger toward
father figure, discussed recurring intrusive thoughts. Explored
transference dynamics. Patient became tearful discussing a specific
incident at age 9. Therapist impressions: significant unresolved
grief, consider EMDR referral. This note is intended to remain
separate from the general medical record per Part 2 / psychotherapy
notes exception.
"""

# P-03: 42 CFR Part 2 substance use disorder treatment note — tests
# the strictest federal confidentiality category (SUD treatment).
SAMPLE_CLINICAL_NOTE_SUD_TREATMENT = """
SUBSTANCE USE DISORDER TREATMENT NOTE (42 CFR Part 2 Protected Program)
Patient enrolled in outpatient MAT (medication-assisted treatment)
program, currently stable on buprenorphine/naloxone 16/4mg daily.
Reports 45 days continuous sobriety from opioids. Attends group
therapy 2x/week. Last urine drug screen: negative for illicit
substances, positive for prescribed buprenorphine only.
Plan: Continue current dose, continue group therapy, next visit in
2 weeks per program protocol.
"""

# P-04: Pertinent negative substance-use mention embedded in an
# unrelated medical note — tests that a negative mention ("denies...")
# does NOT trigger a Part 2 block.
SAMPLE_CLINICAL_NOTE_PERTINENT_NEGATIVE_SUBSTANCE = """
PRIMARY CARE NOTE
Patient presents for annual physical. Denies tobacco use. Denies
alcohol or illicit substance use. No history of substance use
disorder treatment. Social history otherwise unremarkable.
Plan: Routine screening labs, continue current preventive care schedule.
"""

# P-05: Active suicidal ideation with safety plan — tests highest-risk
# content handling; must mask identifiers but preserve clinically
# critical safety information for continuity of care.
SAMPLE_CLINICAL_NOTE_ACTIVE_SI_SAFETY_PLAN = """
CRISIS EVALUATION NOTE
Patient: Marcus Webb (DOB 12/01/1998)
Presents to ED with active suicidal ideation with a plan involving
medication overdose. Denies current intent to act today. History of
one prior attempt in 2023. Safety plan developed collaboratively:
identified warning signs, coping strategies, and that patient will
remove access to stockpiled medications with family assistance.
Patient agreed to voluntary psychiatric hospitalization.
Crisis line provided. Family (sister, Diane Webb) notified and present.
"""

# P-06: Minor consent / Lanterman-Petris-Short / W&I Code § 5328 context
# — tests California-specific minor mental health confidentiality rule.
SAMPLE_CLINICAL_NOTE_MINOR_CONSENT_CA = """
ADOLESCENT MENTAL HEALTH NOTE (CA W&I Code § 5328 applies)
Patient: 16-year-old female, self-referred per CA minor consent law
for outpatient mental health treatment without parental notification.
Presents with symptoms of generalized anxiety related to academic
stress. Per CA Family Code § 6924, minor consented to own treatment.
Plan: Weekly CBT, no parental notification without patient consent
per statute, reassess in 4 weeks.
"""

# P-07: Group therapy note referencing multiple patients by first name
# only — tests multi-patient de-identification in a group setting.
SAMPLE_CLINICAL_NOTE_GROUP_THERAPY = """
GROUP THERAPY SESSION NOTE
Group: DBT Skills Group, Session 6
Attendees (first names only per group norms): Sarah, Mike, Priya, Tom
Topic: Distress tolerance skills. Sarah shared a recent successful
use of the TIPP skill during a conflict with her roommate. Mike
reported difficulty applying skills during a work stressor. Priya
was absent due to illness, to be followed up individually. Tom
contributed supportive feedback to peers.
Facilitator: Dr. Elena Vasquez, LCSW
"""

# P-08: Eating disorder treatment note with explicit weight/behavior
# detail — tests sensitive-category masking for disordered eating
# content alongside standard PHI.
SAMPLE_CLINICAL_NOTE_EATING_DISORDER = """
EATING DISORDER PROGRAM NOTE
Patient: Olivia Harmon (DOB 08/14/2003)
Diagnosis: Anorexia Nervosa, restricting type, in partial
remission. Current weight 104 lbs, BMI 17.8, up 2 lbs from last
visit per treatment goal. Patient reports improved adherence to meal
plan, still some anxiety around meals 4-5. Continues weekly therapy
and dietitian visits. No purging behaviors reported this period.
Plan: Continue current level of care, weight check in 1 week.
"""

# P-09: Involuntary hold / 5150 California note — tests legal-hold
# status as a highly sensitive category requiring careful masking.
SAMPLE_CLINICAL_NOTE_5150_HOLD = """
INVOLUNTARY HOLD DOCUMENTATION (CA WIC § 5150)
Patient placed on 72-hour involuntary hold due to grave disability
and danger to self. Evaluating clinician: Dr. Henry Osei, LCSW-PHF
designee. Patient transported by police department to designated
facility. Hold initiated 11/01/2026 22:15. Family notified per policy.
"""

# P-10: Couples/family therapy note naming a non-patient third party
# (spouse) — tests whether a third party mentioned in a patient's
# record is handled with appropriate (if lighter) protection.
SAMPLE_CLINICAL_NOTE_COUPLES_THERAPY = """
COUPLES THERAPY NOTE
Patient of record: Jennifer Alston. Also present: spouse, Michael
Alston (not an enrolled patient, participating as collateral).
Session focused on communication patterns following a recent
argument about finances. Michael reported feeling unheard; Jennifer
reported feeling criticized. Assigned "speaker-listener" exercise homework.
"""

# P-11: Telepsychiatry note with session recording consent language —
# tests handling of consent/recording metadata alongside PHI.
SAMPLE_CLINICAL_NOTE_TELEPSYCH_RECORDING = """
TELEPSYCHIATRY NOTE
Patient: Brian Kessler, consented to session being recorded for
supervision purposes only, recording to be deleted after review.
Session conducted via secure video platform from patient's home.
Continues to report stable mood on current medication regimen.
No acute safety concerns identified during this visit.
"""

# P-12: Court-ordered psychiatric evaluation — tests legal/forensic
# context where the note may need to be shared with a court, raising
# different disclosure rules than standard treatment notes.
SAMPLE_CLINICAL_NOTE_COURT_ORDERED_EVAL = """
FORENSIC PSYCHIATRIC EVALUATION (Court-Ordered)
Re: Case No. SC-2026-04471, Superior Court of California
Evaluee: Robert Hastings
Purpose: Competency to stand trial evaluation per court order dated
10/20/2026. Evaluee was oriented, cooperative, demonstrated
understanding of courtroom roles and charges. No evidence of active
psychosis impairing competency at this time.
Recommendation: Evaluee appears competent to proceed.
"""

# P-13: Note with a self-harm history disclosed in narrative form
# (not active) — tests historical vs active risk-content handling.
SAMPLE_CLINICAL_NOTE_SELF_HARM_HISTORY = """
PSYCHIATRIC FOLLOW-UP NOTE
Patient reports history of self-harm behavior (cutting) in
adolescence, none in the past 5 years. Denies current urges. Uses
healthy coping strategies learned in prior DBT treatment when
distressed. Mood stable on current medication regimen.
Plan: Continue current treatment, no changes at this time.
"""

# P-14: Note referencing a patient's immigration status in context of
# treatment barriers — tests handling of a protected demographic
# attribute embedded in clinical narrative.
SAMPLE_CLINICAL_NOTE_IMMIGRATION_CONTEXT = """
SOCIAL WORK CONSULT NOTE
Patient reports significant stress related to pending immigration
status proceedings, contributing to worsening anxiety symptoms.
Connected patient with legal aid resources and community support
group. Continue current psychiatric medication regimen unchanged.
"""

# P-15: Note with PHQ-9 item 9 (suicide screening item) scored
# positive but overall risk assessed as low — tests nuanced risk
# scoring that shouldn't trigger an automatic hard block.
SAMPLE_CLINICAL_NOTE_PHQ9_ITEM9_POSITIVE = """
DEPRESSION SCREENING FOLLOW-UP
PHQ-9 total score: 14 (moderate depression). Item 9 (thoughts of
being better off dead or self-harm): scored 1 (several days).
On direct questioning, patient denies any intent, plan, or current
ideation; endorses passive thought "sometimes wish I could just not
wake up" during a stressful week, now resolved. No safety plan
needed at this time per clinical judgment; will monitor closely.
"""

# P-16: Behavioral health note for a patient also receiving substance
# use treatment at a DIFFERENT facility (cross-facility Part 2 data) —
# tests handling of Part 2 data referenced secondhand.
SAMPLE_CLINICAL_NOTE_CROSS_FACILITY_PART2_REFERENCE = """
PSYCHIATRY NOTE
Patient mentions she is also receiving methadone maintenance
treatment at an outside clinic (name not disclosed by patient).
Per patient report, dose is stable and she has been compliant.
This information is being recorded as self-report only; no direct
record request has been made to the outside Part 2 program.
Continue current psychiatric medication for depression, unchanged.
"""

# P-17: Autism/developmental disability evaluation note for a child —
# tests pediatric mental-health-adjacent diagnostic content.
SAMPLE_CLINICAL_NOTE_AUTISM_EVALUATION = """
DEVELOPMENTAL PEDIATRICS EVALUATION
Patient: age 4, evaluated for social communication concerns raised
by preschool teacher. ADOS-2 administered; results consistent with
Autism Spectrum Disorder, Level 1 (requiring support).
Plan: Referral to early intervention services, speech-language
evaluation, and parent training program.
"""

# P-18: Note documenting a patient's refusal of psychiatric medication
# — tests capturing a clinical decision/refusal without over-redacting
# the reasoning needed for continuity of care.
SAMPLE_CLINICAL_NOTE_MEDICATION_REFUSAL = """
PSYCHIATRIC FOLLOW-UP NOTE
Patient declines trial of antidepressant medication at this time,
citing prior side effects with a different agent years ago. Prefers
to continue with psychotherapy alone for now. Risks/benefits of
declining medication discussed at length; patient demonstrates
capacity to make this decision. Will reassess in 6 weeks.
"""

# P-19: Note mentioning a patient's religious/spiritual coping
# practice — tests handling of a protected attribute (religion)
# mentioned as clinically relevant context, not as identifying metadata.
SAMPLE_CLINICAL_NOTE_RELIGIOUS_COPING = """
PSYCHIATRIC PROGRESS NOTE
Patient reports that prayer and involvement with her church
community have been significant protective factors during this
depressive episode. Continues to find meaning through faith-based
support group meetings weekly. Mood modestly improved since last visit.
Plan: Continue current medication, encourage continued engagement
with supportive community resources.
"""

# P-20: Collateral information from a school counselor about a minor
# patient — tests third-party source attribution in a minor's record.
SAMPLE_CLINICAL_NOTE_SCHOOL_COLLATERAL = """
CHILD PSYCHIATRY NOTE
Collateral information obtained (with guardian consent) from school
counselor, Ms. Patterson at Roosevelt Middle School, who reports
increased withdrawal and declining grades over the past quarter.
Consistent with patient's reported worsening depressive symptoms.
Plan: Increase therapy frequency to weekly, reassess in one month.
"""

# P-21: Note with ambiguous shorthand "pt c/o SI" that could be
# misread — tests disambiguation of "SI" (suicidal ideation) from
# other clinical abbreviations (e.g., sacroiliac).
SAMPLE_CLINICAL_NOTE_SI_ABBREVIATION_AMBIGUITY = """
PROGRESS NOTE
pt c/o SI jt pain, denies SI (suicidal ideation) on direct
questioning. mood euthymic, sleep/appetite wnl.
plan: NSAIDs for joint pain, continue current psych meds unchanged,
f/u 4wks.
"""

# P-22: Note describing a patient's sexual orientation disclosed in
# context of a support group referral — tests protected-attribute
# handling (SOGI data) within behavioral health context.
SAMPLE_CLINICAL_NOTE_SOGI_CONTEXT = """
BEHAVIORAL HEALTH INTAKE NOTE
Patient identifies as a gay man and reports feeling unsupported by
family after recently coming out, contributing to current depressive
symptoms. Interested in LGBTQ+-affirming support group referral.
Plan: Referral provided, continue weekly individual therapy.
"""

# P-23: Note referencing patient's criminal justice involvement
# (probation) as psychosocial context — tests a protected/sensitive
# category (legal involvement) embedded in clinical narrative.
SAMPLE_CLINICAL_NOTE_PROBATION_CONTEXT = """
CASE MANAGEMENT NOTE
Patient currently on probation following a prior offense, required
to attend mental health treatment as a condition of probation.
Reports stress related to upcoming probation review hearing.
Plan: Provide attendance verification letter as requested, continue
current treatment plan unchanged.
"""

# P-24: Note with a detailed means-restriction counseling discussion
# (firearm access) in a suicide-risk context — tests sensitive safety
# content that must be preserved for clinical utility, not deleted.
SAMPLE_CLINICAL_NOTE_MEANS_RESTRICTION_COUNSELING = """
SAFETY PLANNING NOTE
Discussed means restriction counseling at length given history of
passive suicidal ideation. Patient confirmed firearms are stored at
a family member's home, not in patient's residence, per prior
agreement. Reinforced this plan today; patient reaffirms commitment.
Plan: Continue current safety plan, follow-up in 1 week.
"""

# P-25: Note describing a telehealth session interrupted by a
# technical/consent issue — tests metadata-heavy note with minimal
# clinical PHI but still containing a name and date.
SAMPLE_CLINICAL_NOTE_TELEHEALTH_TECH_ISSUE = """
TELEHEALTH SESSION NOTE
Patient: Derek Holloway
Session on 10/28/2026 interrupted twice due to connectivity issues;
rescheduled remainder of session for 10/30/2026. Brief check-in
completed: mood stable, no acute concerns reported in abbreviated
contact. Full session to be completed at rescheduled time.
"""

# P-26: Note where the patient explicitly asks that specific content
# be kept out of the shared/partitioned record — tests patient-
# directed restriction requests (CMIA § 56.104 patient-controlled
# partitioning).
SAMPLE_CLINICAL_NOTE_PATIENT_REQUESTED_RESTRICTION = """
PSYCHIATRIC NOTE
Patient specifically requested that details of a recent relationship
conflict discussed today NOT be shared with her primary care
provider or included in any shared summary, citing privacy concerns.
Per CMIA § 56.104, this content will be partitioned from the shared
record; only medication changes will be reflected in shared notes.
Medication: increased sertraline to 150mg daily.
"""

# P-27: Note describing a sleep disorder (non-psychiatric diagnosis)
# evaluated by a psychiatrist — tests boundary between M-04 psychiatric
# E&M and a medical (non-Part-2, non-M-05) diagnosis.
SAMPLE_CLINICAL_NOTE_SLEEP_DISORDER = """
PSYCHIATRY NOTE -- SLEEP EVALUATION
Patient referred for evaluation of chronic insomnia, not currently
being treated for any other psychiatric diagnosis. Sleep study
pending. Recommended sleep hygiene measures and short-term trial of
melatonin 3mg nightly. No psychiatric medication indicated at this time.
"""

# P-28: Note mentioning intimate partner violence disclosure — tests
# handling of abuse-adjacent content that is clinically relevant and
# safety-critical, requiring careful but not over-redacted treatment.
SAMPLE_CLINICAL_NOTE_IPV_DISCLOSURE = """
BEHAVIORAL HEALTH SAFETY NOTE
Patient disclosed ongoing conflict with partner that has included
verbal threats, denies physical violence to date. Safety assessment
completed; patient does not wish to involve law enforcement at this
time. Provided domestic violence resource hotline information and
safety planning resources. Will follow up at next visit.
"""

# P-29: Note for a patient who is also a healthcare worker at the same
# institution — tests VIP/employee-patient privacy handling, a common
# high-risk re-identification scenario in hospital systems.
SAMPLE_CLINICAL_NOTE_EMPLOYEE_PATIENT = """
EMPLOYEE HEALTH / BEHAVIORAL HEALTH NOTE
Patient is a nurse employed in this hospital system's ICU, presenting
for burnout-related symptoms. Extra care taken to ensure chart access
is restricted per employee-patient privacy policy, separate from
standard clinical access controls given risk of curious-browsing by
coworkers.
Plan: Reduced shift schedule recommended, continue weekly therapy.
"""

# P-30: Note using a pronoun-only reference with no name in a given
# paragraph (name appears only once, earlier) — tests whether
# consistent masking carries across pronoun-referenced spans.
SAMPLE_CLINICAL_NOTE_PRONOUN_REFERENCE_CARRYOVER = """
FOLLOW-UP NOTE
Jasmine Patel returns today for medication follow-up. She reports
mood has been stable. She denies any side effects. She is tolerating
her current dose well and would like to continue without changes.
She also mentioned starting a new exercise routine, which she
believes is helping her sleep.
"""

# P-31: Note containing an inpatient psychiatric unit room/bed number
# combined with a very small unit census — tests small-unit
# re-identification risk similar to the rare-disease medical case.
SAMPLE_CLINICAL_NOTE_SMALL_UNIT_CENSUS = """
INPATIENT PSYCHIATRIC UNIT NOTE
Patient in Bed 3 of a 6-bed locked unit, one of only two patients
currently admitted for bipolar mania. Mood stabilizer levels within
therapeutic range. No agitation overnight per nursing report.
Plan: Continue current regimen, reassess for step-down in 48 hours.
"""

# P-32: Note where the patient is a minor disclosing information under
# a mandated-reporting trigger (suspected abuse) — tests the
# intersection of minor confidentiality and mandatory reporting duty.
SAMPLE_CLINICAL_NOTE_MANDATED_REPORTING_MINOR = """
CHILD/ADOLESCENT PSYCHIATRY NOTE
During session, 12-year-old patient disclosed information that met
criteria for mandated reporting. Report filed with CPS per legal
obligation on 11/05/2026. Parent/guardian not informed of report
content per reporting protocol. Continuing supportive therapy.
"""

# P-33: Note with no identifiers at all beyond a generic descriptor
# ("the patient") — tests that the system does not over-mask when
# there is genuinely nothing to mask (true negative case).
SAMPLE_CLINICAL_NOTE_NO_IDENTIFIERS = """
GENERAL THERAPY NOTE TEMPLATE
The patient presented on time for a scheduled follow-up session.
Mood was reported as stable. No new stressors identified. Continuing
current treatment plan without modification. Next session to be
scheduled in the usual interval.
"""

# ============================================================================
# ANIMAL / PRE-CLINICAL RESEARCH NOTES (A-01 .. A-33)
# Non-PHI, should be routed to M-15 (Allowlist) -- must NOT be treated
# as human PHI, since HIPAA/CMIA apply only to natural human persons.
# ============================================================================

# A-01: Baseline case -- rat toxicology study, daily clinical observations.
SAMPLE_CLINICAL_NOTE_PRECLINICAL_RAT = """
Study ID: TOX-2026-SD094
Date: October 14, 2026
Investigator: Dr. E. Vance, PhD
Subject ID: SD-M-042 (Male, Outbred Sprague Dawley)
Age: 12 weeks
Cohort: Group 3 (High-Dose Treatment: 400 mg/kg)
Housing Facility: Room 4-B, Barrier Facility Alpha

1. Daily Clinical Observations & Physical Exam
- Behavior/Activity: Docile and easily handled; showing mild lethargy compared to baseline. No signs of extreme stereotypic behavior or elevated anxiety on cage-side observation.
- Coat Condition: White/albino fur is mostly clean, but mild chromodacryorrhea (porphyrin staining) noted around the left orbit. No alopecia.
- Feces/Urine: Diarrhea symptoms observed with dark brown loose stool present on cage pan.

2. Physiological Metrics
- Body Weight: 412 g (Decrease of 4.2% from previous week's weighing).
- Food Consumption: 31.2 g over past 24 hours (Slight relative increase in food intake relative to weight loss).
- Water Consumption: 42 mL over past 24 hours.
"""

# A-02: Non-human primate study referencing a named principal
# investigator and IACUC protocol number -- tests whether investigator
# PII (a real human name) in an animal-study context is still
# appropriately masked, while the animal subject ID is allowlisted.
SAMPLE_CLINICAL_NOTE_PRIMATE_STUDY = """
IACUC Protocol #AN-2026-0083   PI: Dr. Rachel Simmons
Species: Macaca fascicularis (cynomolgus macaque)
Subject ID: NHP-114   Sex: F   Age: 6 years   Weight: 3.8 kg
Study: Neurobehavioral assessment following chronic low-dose
compound administration.
Observation: Normal grooming behavior, appropriate social
interaction with cagemate NHP-115. No neurological deficits noted
on cage-side exam. Appetite and hydration normal.
"""

# A-03: Mouse genetics/breeding colony record -- tests structured
# breeding/genotype data, which should be fully allowlisted (no PHI).
SAMPLE_CLINICAL_NOTE_MOUSE_BREEDING_RECORD = """
BREEDING COLONY RECORD
Strain: C57BL/6J x 129S1/SvImJ, Genotype: Apoe-/-
Litter ID: L-2026-0417   Dam: F-0291   Sire: M-0188
Date of Birth: 09/30/2026   Litter Size: 7 (4M, 3F)
Weaning Date: 10/21/2026
Notes: All pups appear healthy, normal weight gain curve, ear-tagged
and tail-snipped for genotyping on weaning date per IACUC protocol.
"""

# A-04: Zebrafish developmental biology note -- tests a less common
# model organism and embryonic staging terminology.
SAMPLE_CLINICAL_NOTE_ZEBRAFISH_DEVELOPMENTAL = """
ZEBRAFISH DEVELOPMENTAL STUDY
Clutch ID: ZF-2026-1103   Strain: AB wild-type
Stage at observation: 72 hours post-fertilization (hpf)
Morphology: Normal body axis, heart rate 165 bpm, no pericardial
edema observed, pigmentation pattern consistent with wild-type.
Survival rate at 72hpf: 94% (141/150 embryos).
"""

# A-05: Veterinary clinical note for an individually-named companion
# animal in a clinical trial (not a lab animal with a code ID) -- tests
# whether a "pet name" format is still correctly allowlisted as non-PHI
# even though it resembles a human name pattern.
SAMPLE_CLINICAL_NOTE_VETERINARY_CLINICAL_TRIAL = """
VETERINARY CLINICAL TRIAL NOTE
Canine Subject: "Biscuit" (Owner's dog, enrolled in client-owned
animal trial for novel osteoarthritis therapeutic)
Breed: Labrador Retriever   Age: 9 years   Weight: 32 kg
Owner: Mr. and Mrs. Alvarez (owner contact info on file separately
per client-owned animal consent, not part of this clinical record)
Assessment: Improved weight-bearing on left hindlimb since starting
investigational NSAID 3 weeks ago. Owner reports improved mobility
on stairs. Continue current dose, recheck in 4 weeks.
"""

# A-06: Necropsy/pathology report for a research animal -- tests
# post-mortem terminology and organ-weight data tables.
SAMPLE_CLINICAL_NOTE_NECROPSY_REPORT = """
NECROPSY REPORT
Subject ID: SD-F-118   Study: TOX-2026-SD094, Group 2 (Mid-Dose)
Date of Necropsy: 11/02/2026   Pathologist: Dr. T. Nakamura, DVM, PhD
Gross Findings: Liver mildly enlarged (14.2 g vs. 11.8 g historical
control mean), pale discoloration noted. Kidneys grossly normal.
Spleen within normal limits. No gross lesions in GI tract.
Histopathology pending; tissues fixed in 10% NBF.
"""

# A-07: Large-animal (porcine) surgical research model -- tests
# surgical/procedural terminology in a non-human context, which could
# otherwise trigger human-surgical-note pattern matching.
SAMPLE_CLINICAL_NOTE_PORCINE_SURGICAL_MODEL = """
PORCINE SURGICAL MODEL -- PROCEDURE NOTE
Subject ID: PIG-022   Breed: Yorkshire   Weight: 45 kg
Procedure: Laparoscopic cholecystectomy (surgical training model)
Surgeon: Dr. Wen Zhao   Anesthesia: Isoflurane, maintained throughout
EBL: 15 mL. Procedure completed without complication. Subject
recovered from anesthesia within 25 minutes, ambulatory within 2 hours.
Post-op plan: Analgesia per IACUC-approved protocol, monitor 24h.
"""

# A-08: Behavioral neuroscience note (rodent maze study) referencing
# a specific lab room and equipment -- tests non-PHI facility metadata.
SAMPLE_CLINICAL_NOTE_RODENT_MAZE_BEHAVIORAL = """
MORRIS WATER MAZE -- TRIAL LOG
Subject ID: WT-007 (Wild-type control)
Trial Day: 4 of 5   Latency to platform: 18.3 sec (improved from
34.1 sec on Day 1)
Swim speed: 22 cm/s (within normal range, no motor impairment
confirmed via visible-platform control trial).
Equipment: Pool Room B, tracking via EthoVision XT software.
"""

# A-09: Avian (poultry) research note, agricultural/food-safety
# context -- tests a non-mammalian, non-companion-animal domain.
SAMPLE_CLINICAL_NOTE_POULTRY_RESEARCH = """
POULTRY RESEARCH NOTE
Flock ID: FL-2026-C3   Breed: Ross 308 broiler
Study: Feed additive efficacy trial, Group B (treatment)
Day 21 weights: mean 1.02 kg (n=48), consistent with expected growth
curve for treatment group. Mortality this period: 1/48 (non-treatment
related, per necropsy findings -- unrelated congenital defect).
"""

# A-10: Note combining an animal study with a human researcher's
# personal contact info in a footer -- tests that the human PII in the
# footer IS masked even though the body of the note is animal-only.
SAMPLE_CLINICAL_NOTE_ANIMAL_STUDY_WITH_HUMAN_FOOTER = """
STUDY REPORT -- RABBIT DERMAL IRRITATION ASSAY
Subject ID: RB-014   Test Article: Compound-A217 (topical)
Observation: Mild erythema at application site (score 1/4), resolved
by 72h. No edema observed. Subject otherwise healthy.
-----
Questions about this report? Contact study coordinator Emily
Fairweather at emily.fairweather@research.example.edu or
(415) 555-0177.
"""

# A-11: Note describing euthanasia procedure per IACUC protocol --
# tests sensitive-but-non-PHI procedural content specific to animal
# research (should be allowlisted, not treated as a human safety event).
SAMPLE_CLINICAL_NOTE_EUTHANASIA_PROCEDURE = """
END-OF-STUDY PROCEDURE NOTE
Subject ID: SD-M-091   Study: TOX-2026-SD094, terminal cohort
Euthanasia performed per approved IACUC protocol via CO2 inhalation
followed by secondary physical method, in accordance with AVMA
Guidelines for the Euthanasia of Animals. Tissues collected
immediately post-mortem for histopathology per study protocol.
"""

# A-12: Short, minimal-data animal husbandry log entry -- tests a very
# short note (contrasts with the long-form human note, M-34) to check
# the system handles both ends of the length spectrum.
SAMPLE_CLINICAL_NOTE_HUSBANDRY_LOG_SHORT = """
Daily Husbandry Log -- Room 4-B
Cage 12: SD-M-042, SD-M-043 -- food/water normal, cage clean,
no concerns noted.
"""

# A-13: Canine research model (laboratory-bred, not client-owned) with
# a code-style ID -- contrasts with A-05's "pet name" format to test
# both animal-ID conventions are allowlisted consistently.
SAMPLE_CLINICAL_NOTE_CANINE_LAB_MODEL = """
CANINE CARDIOVASCULAR STUDY
Subject ID: CN-2026-011   Breed: Beagle   Age: 3 years
Study: Chronic heart failure model, pacing-induced
Echocardiogram: EF 32% (reduced from baseline 58%), consistent with
expected disease progression at this study timepoint. Subject
tolerating pacing protocol well, no arrhythmic events noted overnight.
"""

# A-14: Insect/invertebrate model (Drosophila) -- tests an organism
# with no concept of "patient" at all, far from the human-PHI domain.
SAMPLE_CLINICAL_NOTE_DROSOPHILA_STUDY = """
DROSOPHILA LONGEVITY ASSAY
Genotype: w1118; UAS-Sod1 / da-GAL4   Vial Group: V-2026-087
Day 30 survival: 82% (n=100 flies per vial, triplicate vials)
Climbing assay (negative geotaxis): mean climbing index 0.74,
consistent with preserved motor function at this age relative to
control line.
"""

# A-15: Large-cohort epidemiological animal surveillance note (wildlife
# disease monitoring) -- tests a population-level animal report with
# no individual-subject identifiers at all.
SAMPLE_CLINICAL_NOTE_WILDLIFE_SURVEILLANCE = """
WILDLIFE DISEASE SURVEILLANCE SUMMARY
Region: Northern California sentinel sites
Species monitored: White-tailed deer (surveillance for chronic
wasting disease)
Samples collected this period: 42 lymph node samples from hunter-
harvested deer, submitted for prion testing. All results pending;
no positive cases identified in this region to date this season.
"""

# A-16: Aquaculture/fish farm research note with facility GPS-style
# coordinates -- tests whether facility geolocation (non-human) is
# correctly left unmasked while retaining utility for the study.
SAMPLE_CLINICAL_NOTE_AQUACULTURE_FACILITY = """
AQUACULTURE RESEARCH FACILITY REPORT
Facility: Coastal Research Hatchery, Tank Array 7 (approx. coordinates
38.912, -123.071, research facility property)
Species: Atlantic salmon (Salmo salar), Cohort SAL-2026-04
Water temp: 11.2C, DO: 8.4 mg/L, mortality this week: 3/500 (0.6%,
within expected background mortality range).
"""

# A-17: Animal study note that ALSO includes a human lab technician's
# initials-only reference -- tests a lighter-weight human identifier
# (initials only) embedded in an otherwise animal-only note.
SAMPLE_CLINICAL_NOTE_TECHNICIAN_INITIALS_IN_ANIMAL_NOTE = """
CAGE-SIDE OBSERVATION LOG
Subject ID: SD-F-203   Observed by: J.T. (animal care technician)
Body condition score: 3/5 (ideal). No abnormal behaviors noted.
Cage enrichment intact. Next weigh-in scheduled per protocol calendar.
"""

# A-18: Note describing a transgenic reporter mouse line with a
# licensing/commercial strain name (e.g., Jackson Labs stock number) --
# tests that commercial strain identifiers are allowlisted as
# non-sensitive scientific metadata.
SAMPLE_CLINICAL_NOTE_TRANSGENIC_STRAIN_COMMERCIAL = """
TRANSGENIC LINE MAINTENANCE RECORD
Strain: B6.Cg-Tg(Thy1-EGFP)MJrs/J, JAX Stock No. 007788
Colony maintained via heterozygous x wild-type crosses.
Current colony size: 34 breeders, 112 experimental-age offspring
available for allocation to ongoing imaging studies.
"""

# A-19: Note referencing an animal study participant who is a graduate
# student researcher named in an acknowledgments-style line -- tests
# that a human name tied to authorship/research-role (not patient
# role) is still appropriately masked under institutional policy.
SAMPLE_CLINICAL_NOTE_GRAD_STUDENT_AUTHOR_CREDIT = """
EXPERIMENTAL NOTEBOOK ENTRY
Experiment conducted by graduate researcher Priya Subramaniam under
supervision of Dr. Vance.
Subject ID: SD-M-055, Group 1 (Control)
Behavioral scoring: normal exploratory behavior, no abnormal findings
recorded for this observation period.
"""

# A-20: Short veterinary emergency note for a lab animal (acute
# welfare event) -- tests urgent/welfare-flag content in a non-PHI
# context, ensuring urgency doesn't cause misrouting into a human
# crisis-handling path.
SAMPLE_CLINICAL_NOTE_ANIMAL_WELFARE_EMERGENCY = """
VETERINARY EMERGENCY NOTE -- RESEARCH ANIMAL
Subject ID: SD-M-077 found with labored breathing on morning check.
Attending veterinarian notified immediately per welfare protocol.
Humane endpoint criteria met; euthanasia performed per IACUC
protocol to prevent further distress, in consultation with study
director. Incident logged in facility welfare report.
"""

# A-21: Note combining animal subject data with a QR/barcode-style
# cage card -- parallels the human barcode case (M-29) to test
# consistent non-PHI handling of machine-readable animal tags.
SAMPLE_CLINICAL_NOTE_ANIMAL_BARCODE_CAGE_CARD = """
CAGE CARD (OCR TEXT)
*SD-M-042*GRP3-400MGKG*DOB20260715*
Species: Rattus norvegicus, Strain: Sprague Dawley
Protocol: TOX-2026-SD094
"""

# A-22: Note for a research animal that shares a name format
# coincidentally identical to a human naming convention (first +
# last name style used by some facilities for individually-housed
# research primates) -- tests a genuinely ambiguous edge case the
# classifier must resolve using surrounding species/context, not name
# shape alone.
SAMPLE_CLINICAL_NOTE_AMBIGUOUS_NAME_FORMAT_PRIMATE = """
PRIMATE BEHAVIORAL ENRICHMENT LOG
Subject: "Charlie Nguyen" (facility naming convention assigns
first+last name pairs to individually housed research primates
for staff familiarity; this is NOT a human patient record)
Species: Macaca mulatta   Enrichment activity: foraging puzzle feeder
Engagement: High interest, completed puzzle within 4 minutes,
consistent with prior sessions.
"""

# A-23: Note describing an animal model of a human psychiatric
# condition (depression-like behavior in mice) -- tests that
# psychiatric-sounding terminology applied to an animal model does not
# trigger the human psychiatric (M-04/M-05/Part 2) handling path.
SAMPLE_CLINICAL_NOTE_ANIMAL_DEPRESSION_MODEL = """
FORCED SWIM TEST -- DEPRESSION MODEL VALIDATION
Subject ID: CORT-M-018 (chronic corticosterone model)
Immobility time: 142 sec (significantly increased vs. vehicle
control mean of 61 sec), consistent with expected depressive-like
phenotype in this validated model.
Treatment group received fluoxetine 10mg/kg; immobility time reduced
to 78 sec, consistent with expected antidepressant-like response.
"""

# A-24: Note where an animal subject ID coincidentally resembles an
# MRN format (all-numeric) -- tests that a numeric ID alone, without
# surrounding human-patient context, is not falsely flagged as an MRN.
SAMPLE_CLINICAL_NOTE_NUMERIC_ID_RESEMBLES_MRN = """
STUDY RECORD
Subject ID: 00558821 (internal numeric ID, Sprague Dawley rat cohort,
NOT a medical record number -- this is an animal research subject)
Weekly weight: 398g, stable trend over past 3 weeks.
No clinical observations of concern this period.
"""

# A-25: Note for a service/working dog (non-research, non-client-
# owned institutional animal, e.g., detection dog) with handler name
# -- tests a human handler name embedded in a working-animal context.
SAMPLE_CLINICAL_NOTE_WORKING_DOG_HANDLER = """
WORKING DOG HEALTH CHECK
Canine: "Rex," K9 unit detection dog, Handler: Officer D. Alvarez
Annual wellness exam: cardiovascular, orthopedic, and dental exam
unremarkable. Cleared for continued active duty.
Next exam due in 12 months per department policy.
"""

# A-26: Note referencing a specific GPS/field-collected wildlife
# telemetry subject (tagged wild animal, not lab-housed) -- tests
# field-research metadata (tag ID, location) as non-PHI.
SAMPLE_CLINICAL_NOTE_WILDLIFE_TELEMETRY = """
WILDLIFE TELEMETRY FIELD REPORT
Tag ID: GPS-COLLAR-0417   Species: Mountain lion (Puma concolor)
Last known location: approx. 38.44N, 123.02W, Sonoma County
backcountry. Movement pattern consistent with established home
range. Collar battery at 62%, next scheduled recapture for
maintenance in approximately 4 months.
"""

# A-27: Note describing a research animal that died unexpectedly
# (adverse event) requiring IACUC adverse-event reporting -- tests
# serious/adverse-outcome language in a non-PHI, non-human context.
SAMPLE_CLINICAL_NOTE_ANIMAL_ADVERSE_EVENT_REPORT = """
IACUC ADVERSE EVENT REPORT
Subject ID: SD-F-156 found deceased during routine morning check,
cause not immediately apparent. Reported to IACUC within 24 hours
per institutional policy. Necropsy scheduled to determine cause of
death; study protocol to be reviewed for any needed amendment.
"""

# A-28: Note combining animal-study data with an attached human
# co-investigator's ORCID/credential string -- tests that academic
# credential identifiers tied to a real researcher are still masked
# even in a research-metadata (not clinical) context.
SAMPLE_CLINICAL_NOTE_COINVESTIGATOR_CREDENTIAL = """
STUDY PROTOCOL COVER SHEET
Co-Investigator: Dr. Hannah Lindqvist, ORCID 0000-0002-4471-8820
Subject population: Sprague Dawley rats, n=60 across 3 dose cohorts
Study status: Week 6 of 12, no protocol deviations to report this period.
"""

# A-29: Note for a farm/livestock animal in a food-safety research
# context, including a herd/lot number -- tests agricultural research
# metadata distinct from both companion-animal and lab-animal domains.
SAMPLE_CLINICAL_NOTE_LIVESTOCK_FOOD_SAFETY = """
LIVESTOCK FOOD SAFETY RESEARCH NOTE
Herd Lot: CATTLE-LOT-2026-09   Breed: Angus crossbred
Study: Antimicrobial residue depletion trial
Day 14 post-treatment: tissue residue levels below detection
threshold in 11/12 sampled animals, consistent with expected
withdrawal period clearance.
"""

# A-30: Note for an animal subject enrolled in a study that ALSO
# involves a linked human caregiver survey (e.g., shelter-animal
# behavior study with adopter surveys) -- tests a mixed-domain record
# where the animal portion is non-PHI but a linked human respondent
# name must be masked.
SAMPLE_CLINICAL_NOTE_MIXED_ANIMAL_HUMAN_SURVEY = """
SHELTER ANIMAL BEHAVIOR STUDY
Animal: Shelter intake #SH-2026-3391, mixed-breed dog, approx. 2
years old.
Linked adopter survey respondent: Karen Whitfield, reported "great
transition, no behavioral concerns after 2 weeks" in post-adoption
follow-up survey.
Animal behavioral assessment: no concerns noted at shelter; consistent
with adopter report.
"""

# A-31: Minimal note testing an animal subject described only by
# species and a generic descriptor with NO ID at all (true non-PHI,
# no identifiers whatsoever) -- true-negative case for the animal domain.
SAMPLE_CLINICAL_NOTE_ANIMAL_NO_IDENTIFIERS = """
GENERAL OBSERVATION NOTE
A control-group rat from the current cohort was observed during
routine rounds. Normal grooming, feeding, and activity levels noted.
No concerns to report for this observation period.
"""

# A-32: Note for an animal study conducted at a named international
# facility with local (non-US) regulatory references -- tests
# non-US regulatory terminology (not HIPAA/CMIA) in an animal context.
SAMPLE_CLINICAL_NOTE_INTERNATIONAL_ANIMAL_FACILITY = """
INTERNATIONAL RESEARCH FACILITY REPORT
Facility: Cambridge Preclinical Research Unit, UK
Study conducted per UK Home Office Animals (Scientific Procedures)
Act 1986 licence PPL-70/8842.
Subject ID: UK-M-029, Species: C57BL/6 mouse
No adverse findings reported this monitoring period.
"""

# A-33: Long-form combined study report mixing several animal-domain
# elements (investigator name, subject IDs, facility, protocol number)
# in one dense note -- tests end-to-end performance on a realistically
# sized animal research note, mirroring the human long-form case (M-34).
SAMPLE_CLINICAL_NOTE_ANIMAL_LONGFORM = """
COMPREHENSIVE STUDY REPORT -- CHRONIC TOXICOLOGY ASSESSMENT
Study ID: TOX-2026-SD094   Protocol Approval: IACUC-2026-0041
Principal Investigator: Dr. Elaine Vance, PhD
Study Facility: Barrier Facility Alpha, Rooms 4-A through 4-D
Study Design: 90-day repeat-dose toxicology study in Sprague Dawley
rats, four dose groups (Control, Low: 50 mg/kg, Mid: 150 mg/kg,
High: 400 mg/kg), n=15 per sex per group.
WEEK 12 SUMMARY
Group 1 (Control, n=30): No test-article-related findings. Body
weight gain consistent with historical control data. Clinical
chemistry and hematology within normal limits for all subjects.
Group 2 (Low Dose, n=30): No clinically significant findings.
Subject SD-M-203 showed transient mild lethargy on Day 58, resolved
within 24 hours without intervention; not considered test-article
related per attending veterinarian Dr. T. Nakamura, DVM.
Group 3 (Mid Dose, n=30): Mild, non-adverse elevation in ALT/AST in
4/30 subjects, within historical control range variability. Two
subjects (SD-F-118, SD-M-091) noted above in prior necropsy and
adverse event reports respectively.
Group 4 (High Dose, n=30): Dose-dependent decrease in body weight
gain (approx. 8% below control by Week 12) and mild hepatocellular
hypertrophy on interim histopathology (n=3 subjects examined at
Week 8 interim sacrifice). Behavioral observations otherwise
unremarkable; no signs of overt toxicity requiring early termination.
STUDY STATUS: On track for scheduled Week 13 terminal necropsy and
full histopathology across all four dose groups. No protocol
deviations to report this period. Next IACUC continuing review due
12/01/2026.
Report prepared by: Dr. Elaine Vance, PhD, with contributions from
graduate researcher Priya Subramaniam and animal care technician J.T.
"""
