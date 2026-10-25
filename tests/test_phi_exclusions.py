import unittest
from app.phi_exclusions import exclude_false_positive
from app.phi_detector import detect_phi


class ExclusionTests(unittest.TestCase):
    def check(self,text,value,kind,score=.3):
        start=text.index(value)
        return exclude_false_positive(text,{'start':start,'end':start+len(value),'entity_type':kind,'score':score})

    def test_medication_frequency_only(self):
        self.assertTrue(self.check('Takes lisinopril 10 mg daily.','daily','DATE_TIME'))
        self.assertTrue(self.check('Takes 2.5 mg twice daily.','daily','DATE_TIME'))
        self.assertFalse(self.check('Daily: 1980-05-12','1980-05-12','DATE_TIME'))
        self.assertFalse(self.check('DOB daily','daily','DATE_TIME'))
        self.assertFalse(self.check('daily is the name','daily','PERSON'))

    def test_specific_mouse_suffix_only(self):
        text='Synthetic animal-only research: Mouse #402-B6, strain C57BL/6J.'
        self.assertTrue(self.check(text,'B6','US_DRIVER_LICENSE'))
        self.assertFalse(self.check(text,'B6','MEDICAL_RECORD_NUMBER'))
        self.assertFalse(self.check(text,'B6','US_DRIVER_LICENSE',.9))
        self.assertFalse(self.check('Driver license: B6','B6','US_DRIVER_LICENSE'))
        self.assertFalse(self.check('Patient license in animal study: Mouse #402-B6','B6','US_DRIVER_LICENSE'))

    def test_real_presidio_keeps_dates_names_and_contacts(self):
        text='Synthetic patient Jane Doe, email jane.doe@example.com, DOB 1980-05-12, takes lisinopril 10 mg daily.'
        entities=detect_phi(text)
        self.assertFalse(any(e['value']=='daily' for e in entities))
        for value in ['Jane Doe','jane.doe@example.com','1980-05-12']:
            start=text.index(value);end=start+len(value)
            self.assertTrue(any(e['start']<=start and e['end']>=end for e in entities),value)

    def test_real_presidio_mouse_does_not_exempt_humans(self):
        text='Synthetic animal study: Mouse #402-B6 was observed by Jane Doe, email jane.doe@example.com.'
        entities=detect_phi(text)
        self.assertFalse(any(e['value']=='B6' for e in entities))
        self.assertTrue(any('Jane Doe' in e['value'] for e in entities))
        self.assertTrue(any('jane.doe@example.com' in e['value'] for e in entities))
