"""A real NC indexed-name response must not be discarded as a negative."""
import ast
import copy
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import time
import unittest
from unittest.mock import patch
from urllib.parse import urljoin
from bs4 import BeautifulSoup

import registry_snapshot_server as master

ROOT=Path(__file__).resolve().parents[1]
SOURCE=json.loads((ROOT/'testing/fixtures/nc-cure-sma-search-20261220.json').read_text(encoding='utf-8'))


def original_fields():
    soup=BeautifulSoup(SOURCE['main_html'],'html.parser')
    panel=soup.select_one('.usa-accordion__content')
    fields={}
    for label in panel.select('.para-small > .boldSpan'):
        key=label.get_text(' ',strip=True).rstrip(':')
        value=label.parent.get_text(' ',strip=True)[len(label.get_text(' ',strip=True)):]
        fields[key]=re.sub(r'\s+',' ',value).strip()
    fields['profile_url']=urljoin(SOURCE['source_url'],next(a['href'] for a in panel.select('a[href]')
        if '/charities_profile/' in a['href']))
    return fields


class AbbreviationReview(unittest.TestCase):
    def test_original_record_is_retained_for_confirmation_instead_of_a_negative(self):
        fields=original_fields()
        self.assertEqual(fields['CSL Legal Name'],'Families of SMA')
        self.assertEqual(fields['License'],'SL007298')
        self.assertEqual(fields['Extension End Date'],'1/15/2027')
        row=master.nc_charity_record_evidence(fields)
        org=master.checker.Organization('Families of Spinal Muscular Atrophy','363320440')
        baseline=subprocess.check_output(['git','show','65e415f40afb4eae18d9647dfea1d4fd4b38cdde:registry_snapshot_server.py'],
                                         cwd=ROOT,text=True,encoding='utf-8')
        fn=next(n for n in ast.parse(baseline).body if getattr(n,'name','')=='final_four_search_candidate_scores')
        scope=dict(vars(master));exec(compile(ast.Module(body=[fn],type_ignores=[]),'prior-NC-shortlist','exec'),scope)
        self.assertTrue(all(x['decision']=='rejected' for x in scope[fn.name](org.organization_name,org.ein,'NC',row)))
        scores=master.final_four_search_candidate_scores(org.organization_name,org.ein,'NC',row)
        self.assertEqual(scores[-1]['decision'],'possible')
        self.assertEqual(scores[-1]['reason'],'NC_REGISTRY_ABBREVIATION_REVIEW')
        with patch.object(master,'identity_fetch',side_effect=AssertionError('No external source in control')):
            self.assertEqual(master.licensed_charity_identity(org,row,'NC',time.monotonic()+5),'possible')
        self.assertEqual(row['raw_status'],'Current Active')
        self.assertEqual(str(row['extension_end']),'2027-01-15')

    def test_acronym_review_does_not_add_affiliates_or_override_eins_or_other_states(self):
        expected='Families of Spinal Muscular Atrophy'
        # Supplemental adverse controls, not new independently evidenced cases.
        for observed in ['Families of SMA Foundation','Families of SMA North Carolina',
                         'Neighbors of SMA','Families of SM','SMA','Families of Sma']:
            with self.subTest(name=observed):
                self.assertFalse(master.embedded_acronym_review_candidate(expected,observed))
        row=master.nc_charity_record_evidence(original_fields())
        bad=copy.deepcopy(row);bad['ein']='000000001'
        self.assertTrue(all(x['decision']=='rejected' for x in master.final_four_search_candidate_scores(expected,'363320440','NC',bad)))
        for state in ['AL','DC','GA','TN']:
            self.assertTrue(all(x['decision']=='rejected' for x in master.final_four_search_candidate_scores(expected,'363320440',state,row)))

    def test_confirmation_keeps_the_actual_selected_renewal_history(self):
        row=master.nc_charity_record_evidence(original_fields())
        # Source filings captured separately on 2026-12-20: Renewal Charity,
        # 6/22/2026. This is a source-backed regression, not a new organization.
        row.update(renewal=date(2026,6,22),renewal_type='renewal_filing_date',
                   renewal_label='Renewal Charity — Filed Date',
                   renewal_url=row['url'].replace('/charities_profile/','/charities_filings/'),
                   _identity_outcome='possible')
        owner=['local-qa@example.org','offline-device']
        data=dict(state='NC',ein='363320440',organization_name='Families of Spinal Muscular Atrophy',
                  status='Unable to Confirm',success=False,comments='Identity unconfirmed',
                  source_url=row['url'],renewal_date='',renewal_filing_value='')
        with patch.object(master,'trial_identity',return_value={'permanent_staging':True}), \
             patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-test-key'*4),patch.object(master,'log_event'):
            master.attach_identity_review(data,dict(records=[row],search_complete=True,owner=owner))
            review=data['identity_review']
            chosen=master.resolve_identity_review(dict(token=review['token'],ein=data['ein'],state='NC',
                candidate_id=review['candidates'][0]['id'],action='accept',renewal_date='2099-01-01'),*owner)
            self.assertEqual(chosen['status'],'Upcoming Filing')
            self.assertEqual(chosen['renewal_date'],'2026-06-22')
            self.assertEqual(chosen['renewal_date_type'],'renewal_filing_date')
            self.assertEqual(chosen['renewal_date_source_url'],row['renewal_url'])
            self.assertEqual(chosen['renewal_filing_value'],'2026-06-22')
            self.assertIn("extension end date is 2027-01-15",chosen['comments'])
            self.assertIn("original expiration date was 2026-11-15",chosen['comments'])


if __name__=='__main__':unittest.main()
