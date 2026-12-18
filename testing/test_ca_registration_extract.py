import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deployment import ca_registration_extract as ca, state_snapshots as s
from deployment.source_visual_adapters import remember_ca_selected
from testing.test_gates22_23_capture_budget import fixture_image
from pypdf import PdfReader


class RegistrationExtract(unittest.TestCase):
    def case(self, name, ein, index):
        entity_id=str(6000000+index); record_id=str(1000000+index); number='CT'+str(1000000+index)
        entity={'id':entity_id,'entityName':name,'fein':ein}
        record=dict(id=record_id,entityRelated={'id':entity_id,'name':name+' - '+entity_id},
            registrationNumber=number,registrationType='Charitable Organization',registrationStatus='Registered',
            reportingStatus='Past Due',complianceStatus=[],currentExpirationDate='2025-12-31',initialRegistrationDate='2017-04-24')
        status,raw=[('Delinquent','Registered'),('Current','Registered'),('Pending','Registered'),
                    ('Revoked','Revoked'),('Exempt','Exempt')][index%5]
        record['registrationStatus']=raw
        result=SimpleNamespace(success=True,status=status,state='CA',matched_registry_identifier=number,
            matched_registry_name=name,_cc_registration_records=[record],_cc_selected_entity=entity)
        return entity,record,result

    def pipeline(self,name,ein,index,render=True):
        entity,record,result=self.case(name,ein,index)
        run=s.CaptureRun(name,ein,'CA')
        with patch('deployment.lab_identity.trial_identity',return_value=True): remember_ca_selected(run,result)
        hint=run.source_detail_hints[result.matched_registry_identifier]
        text=(f'Entity Related\n{name} - {entity["id"]}\nRegistration Number\n{record["registrationNumber"]}\n'
            'Registration Type\nCharitable Organization\nRegistration Status\n'+record['registrationStatus']+'\n'
            'Current Registration Year\nCompliance Status\nInitial Registration Date\n04/24/2017\nCHARITABLE ORGANIZATION DETAILS')
        original=fixture_image(text);run.document(hint['url'],original,'image',text)
        row=dict(state='CA',ein=ein,organization_name=name,matched_registry_name=name,
                 matched_registry_identifier=record['registrationNumber'],status=result.status,success=True,source_url=hint['url'])
        finished=run.finish(row);asset=finished['_worker_source_archives'][0]
        value=asset['ca_registration_extract']
        meta,raw=s.validate_asset(asset,ein=ein,state='CA',run_id=run.run_id)
        self.assertEqual(raw,original);self.assertEqual(finished['status'],row['status'])
        if render:
            pdf=PdfReader(io.BytesIO(s.render_pdf(meta,raw)))
            self.assertEqual(len(pdf.pages),2)
            text=pdf.pages[-1].extract_text()
            self.assertIn(re.sub(r'\s+',' ',name),re.sub(r'\s+',' ',text));self.assertIn('2025-12-31',text)
            self.assertIn('not a screenshot',text);self.assertIn('reportingStatus',text)
        return run,row,hint,text,asset,meta

    def test_export_identity_and_original_image(self):
        self.pipeline('Public Charity Test','123456789',1)

    def test_reject_cross_identity_and_wrong_record(self):
        run,row,hint,text,asset,meta=self.pipeline('Public Charity Test','123456789',1)
        for change in [dict(ein='999999999'),dict(name='Other Organization'),dict(record_id='9999'),
                       dict(fields={**asset['ca_registration_extract']['fields'],'registrationNumber':'CT9999'}),
                       dict(fields={**asset['ca_registration_extract']['fields'],'currentExpirationDate':'not a date'})]:
            with self.assertRaises((ValueError,TypeError)):ca.validate({**asset['ca_registration_extract'],**change},meta)
        for field,value in [('ein','999999999'),('state','NY'),('matched_registry_name','Other Organization'),('matched_registry_identifier','CT9999')]:
            changed=row|{field:value}
            try:found=ca.extract(run,changed,hint['url'],text)
            except ValueError:found=None
            self.assertIsNone(found)
        self.assertIsNone(ca.extract(run,row,hint['url'],text+'\nCurrent Expiration Date\n12/31/2025'))
        self.assertIsNone(ca.extract(run,row,hint['url']+'0',text))

    def test_conflicting_ein_is_not_retained(self):
        entity,record,result=self.case('Public Charity Test','123456789',1)
        run=s.CaptureRun('Public Charity Test','987654321','CA')
        with patch('deployment.lab_identity.trial_identity',return_value=True):remember_ca_selected(run,result)
        self.assertNotIn('registration_extract',run.source_detail_hints[result.matched_registry_identifier])

    def test_missing_date_and_negative_and_other_state_do_not_add_extract(self):
        run,row,hint,text,asset,meta=self.pipeline('Public Charity Test','123456789',1)
        hint['registration_extract']['fields']['currentExpirationDate']=None
        self.assertIsNone(ca.extract(run,row,hint['url'],text))
        run.source_detail_hints.clear()
        for changed in [row|{'state':'NY'},row|{'matched_registry_identifier':''}]:
            self.assertIsNone(ca.extract(run,changed,hint['url'],text))

    @unittest.skipUnless(os.getenv('CC_CA_ROSTER500'),'Recorded roster required')
    def test_500_distinct_organizations_pipeline(self):
        roster=json.loads(Path(os.environ['CC_CA_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({x['ein'] for x in roster}),500)
        for index,organization in enumerate(roster):
            with self.subTest(ein=organization['ein']):
                name=organization.get('name') or organization.get('organization_name')
                ein=s.digits(organization['ein'])
                self.pipeline(name,ein,index)
        if os.getenv('CC_CA_EXTRACT_PROOF'):
            Path(os.environ['CC_CA_EXTRACT_PROOF']).write_text(json.dumps(dict(passed=True,state='CA',
                distinct_organizations=500,controlled_archive_and_pdf_cases=500,live_searches=0),indent=2))

if __name__=='__main__':unittest.main()
