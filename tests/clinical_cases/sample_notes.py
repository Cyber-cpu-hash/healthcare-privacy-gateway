"""
Sample Synthetic Clinical Notes for Gateway Verification.

These notes are synthetic edge cases curated by Sophia Sun (Product Owner)
to evaluate NER precision, HL7 HCS sensitivity classification, and fail-closed
regulatory compliance rules without exposing real PHI.
"""

# Test Case 1: ACE-Inhibitor Induced Cough with Provider Credential Ambiguity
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
