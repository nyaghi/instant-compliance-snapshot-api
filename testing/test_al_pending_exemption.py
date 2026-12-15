"""Retain unissued pending exemption applications without granting an exemption."""
import ast
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

import registry_snapshot_server as cc

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=json.loads((ROOT/'testing/fixtures/al-pending-exemption-20261215.json').read_bytes())
HEADERS=['Name','License/Registration#','Status','Registration Type','Issued Date',
         'Expiration Date','Address','City','State','Zip','Print']

def payload(rows, query=None):
    data=dict(headers=HEADERS,rows=rows,total=len(rows),complete=True,verification_pending=False)
    if query is not None:data.update(state='AL',query=query)
    return data

def issued(name, identifier='AL26-999'):
    return [name,identifier,'Active','Charitable Organization','01/01/2020',
        (date.today()+timedelta(days=365)).strftime('%m/%d/%Y'),
        '100 Test Road','Example City','AL','35010','']

def lookup(org, rows):
    calls=[]
    def source(query):
        calls.append(query)
        assert query['state']=='AL' and query['operation']=='search'
        return payload(rows,query)
    with patch.object(cc,'licensed_charity_names',return_value=([org.organization_name],[])), \
            patch.object(cc,'reconciled_registry_address',return_value={
                'decision':'corroborated','basis':'Controlled same-EIN office evidence.'}), \
            patch.object(cc,'trial_identity',return_value=None), \
            patch.object(cc,'identity_fetch',side_effect=AssertionError('Unexpected network access')):
        result=cc.final_four_browser_lookup(org,'AL',source)
    return result,calls


class AlabamaPendingExemption(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','59e006f:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8')
        tree=ast.parse(source)
        function=next(n for n in tree.body if getattr(n,'name','')=='al_charity_search_evidence')
        namespace=dict(cc.__dict__)
        exec(compile(ast.Module(body=[function],type_ignores=[]),'baseline-al-parser','exec'),namespace)
        cls.baseline=staticmethod(namespace['al_charity_search_evidence'])

    def setUp(self):
        token=cc.REVIEWED_NAME_CONTEXT.set({})
        self.addCleanup(cc.REVIEWED_NAME_CONTEXT.reset,token)

    def test_exact_source_row_reproduces_baseline_failure_and_remains_unissued(self):
        with self.assertRaisesRegex(ValueError,'identity is missing'):
            self.baseline(payload([FIXTURE['row']]))
        rows=cc.al_charity_search_evidence(payload([FIXTURE['row']]))
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]['registration_identifier_missing'])
        self.assertEqual(rows[0]['status'],'Pending')
        self.assertEqual(rows[0]['raw_status'],'Pending')
        self.assertEqual(rows[0]['license_category'],'Exempted Charity')
        self.assertNotIn(rows[0]['status'],{'Exempt','Current'})

    def test_children_and_nature_unrelated_pending_row_does_not_block_completed_negative(self):
        org=cc.checker.Organization('Children and Nature Network','14-1959018')
        result,calls=lookup(org,[FIXTURE['row']])
        self.assertTrue(result.success)
        self.assertEqual(result.status,'Not Registered')
        self.assertEqual(len(calls),1)
        self.assertFalse(result.matched_registry_identifier)

    def test_matching_pending_exemption_withholds_status_even_beside_issued_record(self):
        org=cc.checker.Organization('Align Network','12-3456789')
        for rows in [[FIXTURE['row']],[FIXTURE['row'],issued(org.organization_name)]]:
            with self.subTest(rows=len(rows)):
                result,_=lookup(org,rows)
                self.assertFalse(result.success)
                self.assertEqual(result.status,'Needs Review')
                self.assertIn('without a public registration number',result.source_note)
                self.assertNotIn('ALROW-',result.source_note)

    def test_numberless_active_or_dated_exemption_and_duplicate_rows_still_fail(self):
        for index,value in [(2,'Active'),(4,'01/01/2026'),(5,'12/31/2027'),(0,'')]:
            row=list(FIXTURE['row']);row[index]=value
            with self.subTest(index=index),self.assertRaises(ValueError):
                cc.al_charity_search_evidence(payload([row]))
        with self.assertRaises(ValueError):
            cc.al_charity_search_evidence(payload([FIXTURE['row'],FIXTURE['row']]))
        for change in [{'total':2},{'complete':False},{'verification_pending':True}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                cc.al_charity_search_evidence(payload([FIXTURE['row']])|change)

    def test_only_approved_alabama_and_nc_functions_changed(self):
        before=ast.parse(subprocess.check_output(['git','show','59e006f:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8'))
        after=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf-8'))
        for name in ['al_charity_search_evidence','nc_covering_query_plan']:
            old=next(n for n in before.body if getattr(n,'name','')==name)
            new=next(n for n in after.body if getattr(n,'name','')==name)
            after.body[after.body.index(new)]=old
        self.assertEqual(ast.dump(before),ast.dump(after))

    @unittest.skipUnless(os.getenv('CC_AL_ROSTER500'),'Recorded 500-organization roster required')
    def test_500_distinct_recorded_organizations(self):
        roster=json.loads(Path(os.environ['CC_AL_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500)
        self.assertEqual(len({r['ein'] for r in roster}),500)
        proof=[]
        for item in roster:
            with self.subTest(ein=item['ein']):
                org=cc.checker.Organization(item['name'],item['ein'])
                good=issued(item['name'])
                self.assertEqual(self.baseline(payload([good])),cc.al_charity_search_evidence(payload([good])))
                primary,_=lookup(org,[good])
                retained,_=lookup(org,[FIXTURE['row'],good])
                self.assertTrue(primary.success)
                self.assertEqual((retained.success,retained.status,retained.matched_registry_identifier),
                    (primary.success,primary.status,primary.matched_registry_identifier))
                negative,_=lookup(org,[FIXTURE['row']])
                self.assertNotIn(negative.status,{'Current','Upcoming Filing','Exempt'})
                pending=list(FIXTURE['row']);pending[0]=item['name']
                matched,_=lookup(org,[pending])
                ambiguous,_=lookup(org,[pending,good])
                for result in [matched,ambiguous]:
                    self.assertFalse(result.success)
                    self.assertEqual(result.status,'Needs Review')
                proof.append(dict(ein=item['ein'],name=item['name'],healthy=primary.status,
                    issued_with_unrelated_pending=retained.status,unrelated_pending=negative.status,
                    matching_pending=matched.status,matching_pending_and_issued=ambiguous.status))
        self.assertEqual(len(proof),500)
        if os.getenv('CC_AL_PROOF500'):
            Path(os.environ['CC_AL_PROOF500']).write_text(json.dumps(dict(passed=True,state='AL',
                distinct_organizations=500,controlled_master_lookup_cases=2500,
                paired_healthy_parser_cases=500,live_searches=0,rows=proof),indent=2))


if __name__=='__main__':unittest.main()
