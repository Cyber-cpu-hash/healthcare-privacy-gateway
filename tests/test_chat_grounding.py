import json
import unittest
from app.chat_grounding import verify_answer, answer_schema, INSUFFICIENT


class GroundingTests(unittest.TestCase):
    def test_schema_enumerates_only_user_sentences_and_bounds_candidates(self):
        messages=[{'role':'user','content':'No fever. Takes 2.5 mg daily.'},
                  {'role':'assistant','content':'Invented examination.'}]
        props=answer_schema(messages)['properties']['evidence']['items']['properties']
        self.assertEqual(props['source_id']['enum'],['U1'])
        self.assertEqual(props['quote']['enum'],['No fever.','Takes 2.5 mg daily.'])
        long=[{'role':'user','content':'\n'.join(f'Line {i}.' for i in range(300))}]
        self.assertEqual(len(answer_schema(long)['properties']['evidence']['items']['properties']['quote']['enum']),200)

    def answer(self, quote, source='U1', messages=None):
        return verify_answer(json.dumps({'status':'answered','evidence':[
            {'source_id':source,'quote':quote}]}), messages or [{'role':'user','content':
                'No chest pain. Blood pressure is 128/78. Takes lisinopril 10 mg daily.'}])

    def test_exact_numeric_fact_passes(self):
        reply, result=self.answer('Blood pressure is 128/78.')
        self.assertEqual(reply,'Blood pressure is 128/78.')
        self.assertEqual(result['status'],'verified_excerpts')

    def test_invented_numbers_units_dates_and_normal_findings_rejected(self):
        for quote in ['Blood pressure is 130/85.', 'Blood pressure is 128/78 mmHg.',
                      'No fever.', 'Normal examination.', 'Takes lisinopril 20 mg daily.',
                      'Visit was on 2026-01-01.']:
            with self.subTest(quote=quote):
                self.assertEqual(self.answer(quote)[0],INSUFFICIENT)

    def test_negation_and_numeric_substrings_cannot_be_dropped(self):
        for quote in ['chest pain.', '128/78.', 'Takes lisinopril 10 mg']:
            self.assertEqual(self.answer(quote)[0],INSUFFICIENT)
        self.assertEqual(self.answer('No chest pain.')[0],'No chest pain.')

    def test_assistant_and_missing_sources_not_evidence(self):
        messages=[{'role':'user','content':'What is the pressure?'},
                  {'role':'assistant','content':'Blood pressure is 130/85.'},
                  {'role':'user','content':'Repeat the pressure.'}]
        for source in ['U1','U2','U3','A1']:
            self.assertEqual(self.answer('Blood pressure is 130/85.',source,messages)[0],INSUFFICIENT)

    def test_structural_errors_and_extra_freeform_claims_rejected(self):
        for raw in ['not JSON','null','[]',
                    '{"status":"answered","evidence":[],"answer":"Normal examination"}',
                    '{"status":"answered","status":"insufficient_information","evidence":[]}',
                    '{"status":"answered","evidence":[{"source_id":[],"quote":"x"}]}']:
            self.assertEqual(verify_answer(raw,[])[0],INSUFFICIENT)

    def test_insufficient_information_and_unicode(self):
        result=verify_answer('{"status":"insufficient_information","evidence":[]}',[])
        self.assertEqual(result[1]['status'],'insufficient_information')
        self.assertEqual(self.answer('Zoë has no fever.',messages=[{'role':'user','content':'Zoë has no fever.'}])[0],'Zoë has no fever.')

    def test_quote_cannot_use_wrong_person_source(self):
        messages=[{'role':'user','content':'[PERSON_001] has no fever.'},
                  {'role':'assistant','content':'Any response.'},
                  {'role':'user','content':'[PERSON_002] has a fever.'}]
        self.assertEqual(self.answer('[PERSON_001] has a fever.','U1',messages)[0],INSUFFICIENT)
        self.assertEqual(self.answer('[PERSON_002] has a fever.','U1',messages)[0],INSUFFICIENT)

    def test_dose_decimal_and_email_not_split(self):
        text='Contact [EMAIL_ADDRESS_001]. Takes 2.5 mg daily.'
        self.assertEqual(self.answer('Takes 2.5 mg daily.',messages=[{'role':'user','content':text}])[0],'Takes 2.5 mg daily.')
