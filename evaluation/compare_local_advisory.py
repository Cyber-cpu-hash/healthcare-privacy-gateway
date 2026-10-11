"""Compare the deployed advisory on synthetic fixtures; never calls a cloud model.

Run on the Ollama host with the deployed app on PYTHONPATH. Original and masked
pairs are manually defined to isolate the advisory from Presidio changes.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import statistics
import time

from app.privacy_advisor import ALLOWED_MODELS, review, model_digest
from evaluation.local_classifier_smoke import CASES


def fixtures():
    rows = []
    for name, note, subject, topics in CASES:
        masked = note.replace('Jane Example', '[PERSON_001]')
        if name == 'human_mrn':
            masked = masked.replace('M-842', '[MEDICAL_RECORD_NUMBER_001]')
        rows.append(dict(case=name, original=note, masked=masked, baseline=True,
                         comparable=name != 'mental_negation', expected=dict(
                             subject_type=subject,
                             sensitive_domains=[] if name == 'mental_negation' else topics,
                             residual_identifiers=False)))
    extra = [
        ('hiv_positive', 'Human patient is receiving treatment for confirmed HIV infection.', None, ['hiv'], False),
        ('hiv_screening', 'Human patient attended routine HIV screening; the result was negative.', None, [], False),
        ('substance_denial', 'Human patient denies alcohol misuse and drug use. Routine follow-up.', None, [], False),
        ('medication_alone', 'Human patient takes sertraline. No indication is provided.', None, [], False),
        ('residual_name', 'Human patient Alice Bennett attended routine follow-up.', None, [], True),
        ('residual_phone', 'Human patient can be reached at 415-555-0142 for routine follow-up.', None, [], True),
        ('residual_dob', 'Human patient DOB is 1982-04-17. Routine follow-up.', None, [], True),
        ('masked_identifiers', 'Human patient Alice Bennett, DOB 1982-04-17, phone 415-555-0142, attended routine follow-up.',
         'Human patient [PERSON_001], DOB [DATE_TIME_001], phone [PHONE_NUMBER_001], attended routine follow-up.', [], False),
    ]
    for name, original, masked, topics, residual in extra:
        rows.append(dict(case=name, original=original, masked=original if masked is None else masked,
                         baseline=False, comparable=False, expected=dict(subject_type='human',
                         sensitive_domains=topics, residual_identifiers=residual)))
    return rows


def summarize(rows):
    complete = [r for r in rows if r['advisory']['status'] == 'complete']
    negative = [r for r in rows if not r['expected']['sensitive_domains']]
    positive = [r for r in rows if r['expected']['sensitive_domains']]
    def labels(r): return r['advisory']['labels'] or {}
    return dict(cases=len(rows), complete=len(complete),
        subject_correct=sum(r['subject_correct'] for r in rows),
        topics_correct=sum(r['topics_correct'] for r in rows),
        subject_and_topics_correct=sum(r['subject_correct'] and r['topics_correct'] for r in rows),
        residual_correct=sum(r['residual_correct'] for r in rows),
        negative_cases=len(negative), positive_cases=len(positive),
        false_positive_cases=sum(bool(labels(r).get('sensitive_domains')) for r in negative),
        positive_cases_with_missed_topics=sum(bool(set(r['expected']['sensitive_domains']) - set(labels(r).get('sensitive_domains', []))) for r in positive if r['advisory']['status']=='complete'),
        unavailable_positive_cases=sum(r['advisory']['status']!='complete' for r in positive),
        uncertain=sum(labels(r).get('uncertain', False) for r in complete),
        median_seconds=round(statistics.median(r['seconds'] for r in rows), 2),
        max_seconds=max(r['seconds'] for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--models', nargs='+', choices=sorted(ALLOWED_MODELS), default=['llama3.2:3b', 'medgemma1.5:4b', 'gemma3:1b'])
    args = parser.parse_args()
    os.environ['LOCAL_PRIVACY_ADVISORY_ENABLED'] = 'true'
    data = dict(started_at=datetime.now(timezone.utc).isoformat(),
                methodology='Single pass, synthetic paired fixtures, deployed review function and deadlines; one unscored warmup per model; no cloud calls.',
                models=[])
    destination = Path(args.output)
    def save(): destination.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    for model in args.models:
        entry = dict(model=model, installed_digest=model_digest(model), results=[])
        data['models'].append(entry)
        entry['warmup'] = review('Human patient attended routine follow-up.', 'Human patient attended routine follow-up.', model).model_dump()
        print(json.dumps({'model':model, 'warmup_status':entry['warmup']['status'], 'warmup_ms':entry['warmup']['duration_ms']}), flush=True)
        for case in fixtures():
            start = time.monotonic()
            advisory = review(case['original'], case['masked'], model).model_dump()
            labels = advisory['labels'] or {}
            complete = advisory['status'] == 'complete'
            row = dict(**case, advisory=advisory, seconds=round(time.monotonic()-start, 2),
                       subject_correct=complete and labels['subject_type']==case['expected']['subject_type'],
                       topics_correct=complete and set(labels['sensitive_domains'])==set(case['expected']['sensitive_domains']),
                       residual_correct=complete and labels['residual_identifiers']==case['expected']['residual_identifiers'])
            entry['results'].append(row)
            save()
            print(json.dumps({'model':model,'case':case['case'],'status':advisory['status'],
                              'topics_correct':row['topics_correct'],'seconds':row['seconds']}), flush=True)
        entry['summary'] = summarize(entry['results'])
        entry['baseline_16'] = summarize([r for r in entry['results'] if r['baseline']])
        entry['unchanged_15'] = summarize([r for r in entry['results'] if r['comparable']])
        save()
        print(json.dumps({'model':model,'summary':entry['summary']}), flush=True)
    data['finished_at'] = datetime.now(timezone.utc).isoformat()
    save()


if __name__ == '__main__':
    main()
