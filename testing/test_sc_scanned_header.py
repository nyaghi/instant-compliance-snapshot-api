"""Supplemental adverse controls using original header OCR; no cohort count."""
import copy,json,time,unittest
from pathlib import Path
from unittest.mock import Mock
from PIL import Image
from deployment.sc_form990_header import scanned_employer_ein
F=Path(__file__).parent/'fixtures/me-sc-random30-20261224'

class ScannedHeaderControls(unittest.TestCase):
    def read(self,rows):
        return scanned_employer_ein(Mock(return_value=(rows,None)),Image.new('RGB',(980,455)),time.monotonic()+5)

    def test_original_printed_labels_and_confident_number(self):
        rows=json.loads((F/'sc-original-scanned-header-ocr.json').read_bytes())
        self.assertEqual(self.read(rows),'540678752')

    def test_small_original_label_requires_independent_high_resolution_confirmation(self):
        rows=json.loads((F/'sc-iona-original-header-ocr.json').read_bytes())
        confirmation=json.loads((F/'sc-iona-original-label-highres-ocr.json').read_bytes())
        self.assertEqual(self.read(rows),'')
        for confirmed,expected in [(confirmation,'133508093'),([['D Employer identification number',.94]],''),([['Firm EIN',.999]],'')]:
            engine=Mock(side_effect=[(rows,None),(confirmed,None)])
            value=scanned_employer_ein(engine,Image.new('RGB',(980,455)),time.monotonic()+5,high_resolution=Image.new('RGB',(1960,910)))
            self.assertEqual(value,expected)
            self.assertEqual(engine.call_count,2)

    def test_missing_or_conflicting_form_labels_never_supply_identity(self):
        rows=json.loads((F/'sc-original-scanned-header-ocr.json').read_bytes())
        for phrase in ['990','ReturnofOrganizationExemptFromIncomeTax','D Employer identification number']:
            with self.subTest(phrase=phrase):self.assertEqual(self.read([r for r in rows if r[1]!=phrase]),'')
        for replacement in ['Preparer identification number','Firm EIN']:
            changed=copy.deepcopy(rows)
            next(r for r in changed if r[1]=='D Employer identification number')[1]=replacement
            self.assertEqual(self.read(changed),'')
        changed=copy.deepcopy(rows);next(r for r in changed if r[1]=='990')[1]='990-T'
        self.assertEqual(self.read(changed),'')

    def test_ambiguous_unreadable_or_misplaced_digits_are_rejected(self):
        rows=json.loads((F/'sc-original-scanned-header-ocr.json').read_bytes())
        number=next(r for r in rows if r[1]=='54-0678752')
        self.assertEqual(self.read(rows+[copy.deepcopy(number)]),'')
        uncertain_duplicate=copy.deepcopy(number);uncertain_duplicate[2]=.98
        self.assertEqual(self.read(rows+[uncertain_duplicate]),'')
        for mutation in ['confidence','above_label','left_column']:
            changed=copy.deepcopy(rows);value=next(r for r in changed if r[1]=='54-0678752')
            if mutation=='confidence':value[2]=.95
            elif mutation=='above_label':value[0]=[[758,100],[824,100],[824,115],[758,115]]
            else:value[0]=[[20,240],[90,240],[90,255],[20,255]]
            with self.subTest(mutation=mutation):self.assertEqual(self.read(changed),'')

if __name__=='__main__':unittest.main()
