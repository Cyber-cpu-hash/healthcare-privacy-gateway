"""
Sample Synthetic Clinical Notes for Gateway Verification.

These notes are synthetic edge cases curated by Sophia Sun (Product Owner)
to evaluate NER precision, HL7 HCS sensitivity classification, and fail-closed
regulatory compliance rules without exposing real PHI.
"""
# ============================================================================
# Test Case 1: ACE-Inhibitor Induced Cough with Provider Credential Ambiguity
# ============================================================================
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
   Cough expected to resolve within 1–4 weeks.
2. Hypertension, controlled.
   Plan: Continue lifestyle measures; recheck BP at follow-up.
Follow-Up: 4 weeks, sooner if cough worsens or new symptoms.
"""

# ==================================================================================
# Test Case 2: Outpatient Psychiatric Evaluation & Management (M-04 / CMIA § 56.104)
# ==================================================================================
SAMPLE_CLINICAL_NOTE_PSYCHIATRY = """
Date: 03/02/2026 | Service: Psychiatric Evaluation & Management, 25 min | CPT: 99214 | Provider: Dr. Angela Reyes, MD
Subjective: Patient is a 34-year-old male presenting for one-month follow-up of Major Depressive Disorder with Anxious Distress (F32.1). He has been on sertraline 100mg daily for six weeks. Reports moderate improvement in mood — "I feel like I can function better" — but ongoing anxiety, particularly in the morning before work. Denies side effects except mild initial nausea (now resolved). Reports adherence to medication. Denies suicidal ideation, intent, or plan. Denies manic or hypomanic symptoms. Denies alcohol or substance use. Sleep has improved from 4 hours to approximately 6 hours per night. Appetite restored to baseline.

Objective: Patient arrived on time and was cooperative. Appearance appropriate. Alert and oriented x4. Speech fluent and goal-directed. Mood "better but anxious." Affect mildly anxious but reactive. Thought process linear and coherent. No perceptual disturbances. No cognitive impairment apparent. PHQ-9: 10 (mild depression, down from 18 at intake). GAD-7: 12 (moderate anxiety). Weight stable.

Assessment: Patient is demonstrating a partial response to sertraline 100mg at six-week mark. PHQ-9 has improved by 8 points; however, GAD-7 score indicates residual anxiety requiring targeted intervention. Tolerability is good. Differential consideration: anxiety symptoms may benefit from augmentation or addition of a structured therapy approach. No safety concerns. No signs of medication-induced hypomania or mania.

Plan: Continue sertraline 100mg daily. Discussed augmentation options; patient prefers to add structured therapy before medication adjustment. Referral placed for weekly individual CBT with clinic therapist. Patient to track anxiety triggers in journal. Return in four weeks for reassessment. Patient provided crisis line number and verbalized understanding. Next appointment: 03/30/2026.
"""

# =======================================================================================
# Test Case 3: Pre-clinical Toxicology & Animal Study (M-15 Non-PHI / Sprague Dawley Rat)
# =======================================================================================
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
