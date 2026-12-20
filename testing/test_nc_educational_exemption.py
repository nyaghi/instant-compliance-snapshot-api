"""Original NC educational-exemption regression; synthetic adverse controls count zero."""
import contextlib
import io
import json
from datetime import date,timedelta
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from testing.replay_nc_source_bundle import run

FIXTURE=Path(__file__).parent/'fixtures/nc-current-educational-exemption-original-20261220'


class EducationalExemption(unittest.TestCase):
    def test_original_issued_educational_exemption_prior_failure_and_candidate(self):
        scope=dict(vars(master))
        exec(compile((FIXTURE/'PRIOR-PROFILE-EVIDENCE.py').read_text(encoding='utf-8'),'prior-profile-evidence','exec'),scope)
        with tempfile.TemporaryDirectory() as folder,contextlib.redirect_stdout(io.StringIO()):
            prior=Path(folder)/'prior';candidate=Path(folder)/'candidate'
            shutil.copytree(FIXTURE,prior);shutil.copytree(FIXTURE,candidate)
            with patch.object(master,'nc_charity_profile_evidence',scope['nc_charity_profile_evidence']):
                with self.assertRaises(AssertionError):run(prior)
            self.assertEqual(json.loads((prior/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))['final_result']['status'],'Current')
            self.assertTrue(run(candidate))
            result=json.loads((candidate/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))
            self.assertEqual(result['final_result']['status'],'Exempt')
            self.assertIn('131F-3(4)',result['final_result']['comments'])
            self.assertTrue(result['comments_evidence_link_checked'])

    def test_exemption_basis_cannot_override_adverse_pending_issued_or_date_guards(self):
        url='https://www.sosnc.gov/online_services/search/charities_profile/90000001'
        card={'name':'Independent Education Foundation','identifier':'EX900001','license_category':'CSL Exempt Organization','url':url}
        profile={'Name':card['name'],'Registration #':card['identifier'],'Status':'Current Active',
                 'Expiration Date':'','Last Application Date':'12/11/2018','Street':'100 College Road',
                 'City':'Boston','State':'MA','Zip':'02111','profile_url':url,
                 'CSL Exemption Type':'131F-3(4) Educational Institution'}
        self.assertEqual(master.nc_charity_profile_evidence(card,profile)['status'],'Exempt')
        for changes in [{'CSL Exemption Type':''},{'CSL Exemption Type':'Not CSL Exempt'},
                        {'CSL Exemption Type':'131F-3(3) < $50,000/yr w/o compensating'}]:
            self.assertNotEqual(master.nc_charity_profile_evidence(card,{**profile,**changes})['status'],'Exempt')
        self.assertEqual(master.nc_charity_profile_evidence(card,{**profile,'Status':'Denied'})['status'],'Delinquent')
        self.assertEqual(master.nc_charity_profile_evidence(card,{**profile,'Status':'Withdrawn'})['status'],'Closed / Withdrawn / Canceled')
        past=(date.today()-timedelta(days=1)).strftime('%m/%d/%Y')
        self.assertEqual(master.nc_charity_profile_evidence(card,{**profile,'Expiration Date':past})['status'],'Delinquent')
        future=(date.today()+timedelta(days=365)).strftime('%m/%d/%Y')
        sl={**card,'identifier':'SL900001','license_category':'Charitable Organization'}
        self.assertEqual(master.nc_charity_profile_evidence(sl,{**profile,'Registration #':'SL900001','Expiration Date':future})['status'],'Current')
        with self.assertRaises(ValueError):master.nc_charity_profile_evidence(card,{**profile,'Registration #':'EX900002'})


if __name__=='__main__':unittest.main()
