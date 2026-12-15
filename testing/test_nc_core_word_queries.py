"""NC retrieval must not count a preposition as a second identity word."""
import ast
import copy
from datetime import date,timedelta
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

import registry_snapshot_server as cc

ROOT=Path(__file__).resolve().parents[1]
NEW_PLAN=cc.nc_covering_query_plan
MATH={'name':'Association for Women in Mathematics, Inc.','ein':'237354959',
      'aliases':['Association For Women In Mathematics Inc','ASSOCIATION OF WOMEN IN MATHEMATICS, INC.']}

def run_case(case,planner=NEW_PLAN,positive=False,fail_broad=False,incomplete=False):
    calls=[]
    name=case['name'];ein=case['ein'];expires=(date.today()+timedelta(days=365)).strftime('%m/%d/%Y')
    url='https://www.sosnc.gov/online_services/search/charities_profile/12345678'
    card={'CSL Legal Name':name,'CSL Type':'Charitable Organization','Status':'Current Active',
          'License':'SL123456','Expiration Date':expires,'profile_url':url}
    def source(query):
        calls.append(copy.deepcopy(query))
        if query['operation']=='search':
            if fail_broad and query['name'].casefold()=='women in':
                raise ValueError('Observed broad source pagination incomplete')
            rows=[card] if positive else []
            return dict(query=query,state='NC',complete=not incomplete,verification_pending=False,
                        search_mode=query.get('search_mode','STARTS_WITH'),rows=copy.deepcopy(rows),total=len(rows))
        if query['operation']=='detail':
            return dict(query=query,complete=True,fields={'Name':name,'Registration #':'SL123456',
                'Status':'Current Active','Expiration Date':expires,'Last Application Date':'01/01/2026',
                'Street':'100 Test Road','City':'Example City','State':'VA','Zip':'20151','profile_url':url})
        raise AssertionError('Unexpected query operation '+query['operation'])
    token=cc.REVIEWED_NAME_CONTEXT.set({ein:tuple(case.get('aliases',[]))})
    try:
        with patch.object(cc,'trial_identity',return_value={'permanent_staging':True}), \
                patch.object(cc,'nc_covering_query_plan',planner), \
                patch.object(cc,'reconciled_registry_address',return_value={'decision':'corroborated','basis':'Controlled same-EIN office.'}), \
                patch.object(cc,'licensed_charity_street_evidence',return_value={}), \
                patch.object(cc,'identity_fetch',side_effect=AssertionError('Unexpected network access')):
            result=cc.final_four_browser_lookup(cc.checker.Organization(name,ein),'NC',source,time.monotonic()+20)
        return result,calls
    finally:
        cc.REVIEWED_NAME_CONTEXT.reset(token)


class CoreWordQueries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','6513034:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8')
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='nc_covering_query_plan')
        namespace=dict(cc.__dict__)
        exec(compile(ast.Module(body=[node],type_ignores=[]),'baseline-nc-plan','exec'),namespace)
        cls.old=staticmethod(namespace['nc_covering_query_plan'])

    def test_observed_math_broad_search_fails_baseline_and_repair_completes(self):
        with self.assertRaisesRegex(ValueError,'broad source pagination'):
            run_case(MATH,self.old,fail_broad=True)
        result,calls=run_case(MATH,fail_broad=True)
        self.assertEqual(result.status,'Not Registered')
        self.assertTrue(result.success)
        self.assertEqual(calls[0]['name'].casefold(),'women mathematics')
        self.assertEqual(calls[0]['search_mode'],'ALL_WORDS')
        self.assertFalse(any(q.get('name','').casefold()=='women in' for q in calls))

    def test_positive_identity_and_profile_remain_required(self):
        before,_=run_case(MATH,self.old,positive=True)
        after,calls=run_case(MATH,positive=True,fail_broad=True)
        self.assertEqual((after.success,after.status,after.matched_registry_identifier),
                         (before.success,before.status,before.matched_registry_identifier))
        self.assertTrue(after.success)
        self.assertTrue(any(q['operation']=='detail' for q in calls))

    def test_incomplete_source_still_cannot_produce_negative(self):
        with self.assertRaises(ValueError):run_case(MATH,incomplete=True)

    def test_source_count_disagreement_still_rejected(self):
        query=dict(state='NC',operation='search',name='International Horn Society')
        rows=[{'CSL Legal Name':'International Horn Society','CSL Type':'In-Process',
               'Status':'In-Process','License':'','Expiration Date':'',
               'profile_url':f'https://www.sosnc.gov/online_services/search/charities_profile/{n}'}
              for n in [19485467,19710710,21017851]]
        with patch.object(cc,'trial_identity',return_value={'permanent_staging':True}),self.assertRaises(ValueError):
            cc.final_four_search_evidence(dict(query=query,complete=True,verification_pending=False,
                search_mode='STARTS_WITH',total=2,rows=rows),'NC',query)

    def test_only_nc_planner_changed_since_alabama_release(self):
        before=ast.parse(subprocess.check_output(['git','show','6513034:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8'))
        after=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf-8'))
        old=next(n for n in before.body if getattr(n,'name','')=='nc_covering_query_plan')
        new=next(n for n in after.body if getattr(n,'name','')=='nc_covering_query_plan')
        after.body[after.body.index(new)]=old
        self.assertEqual(ast.dump(before),ast.dump(after))

    @unittest.skipUnless(os.getenv('CC_NC_ROSTER500'),'Recorded 500-organization roster required')
    def test_500_distinct_recorded_organizations(self):
        cases=json.loads(Path(os.environ['CC_NC_ROSTER500']).read_bytes())
        self.assertEqual(len(cases),500)
        self.assertEqual(len({x['ein'] for x in cases}),500)
        proof=[]
        for case in cases:
            with self.subTest(ein=case['ein']):
                token=cc.REVIEWED_NAME_CONTEXT.set({case['ein']:tuple(case.get('aliases',[]))})
                try:
                    org=cc.checker.Organization(case['name'],case['ein'])
                    required,generated=cc.licensed_charity_names(org)
                    probes=cc.nc_grouped_all_words_probes(required,generated)
                    plan,coverage,modes,_=NEW_PLAN(required,generated,probes,case['name'])
                    for target in required:
                        self.assertTrue(any(cc.nc_all_words_covers(modes[q],target) if q in modes
                            else target.casefold().startswith(q.casefold()) for q in plan),target)
                finally:cc.REVIEWED_NAME_CONTEXT.reset(token)
                before,old_calls=run_case(case,self.old,positive=True)
                after,new_calls=run_case(case,positive=True)
                self.assertEqual((after.success,after.status,after.matched_registry_identifier),
                                 (before.success,before.status,before.matched_registry_identifier))
                negative,empty_calls=run_case(case)
                self.assertEqual(negative.status,'Not Registered')
                self.assertTrue(negative.success)
                proof.append(dict(ein=case['ein'],name=case['name'],reviewed_targets=len(required),
                    plan_preserves_all_targets=True,positive=after.status,negative=negative.status,
                    old_first=old_calls[0] if old_calls else None,new_first=new_calls[0] if new_calls else None))
        self.assertEqual(len(proof),500)
        if os.getenv('CC_NC_PROOF500'):
            Path(os.environ['CC_NC_PROOF500']).write_text(json.dumps(dict(passed=True,state='NC',
                distinct_organizations=500,controlled_master_lookups=1500,
                reviewed_plan_coverage_cases=500,live_searches=0,rows=proof),indent=2))


if __name__=='__main__':unittest.main()
