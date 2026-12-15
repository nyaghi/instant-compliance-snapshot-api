"""Actual generic navigation timeout at the existing optional CO name cutoff."""
import ast,json,os,subprocess,types,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c
from deployment.co_budget import STOP

ROOT=Path(__file__).resolve().parents[1]
URL='https://www.coloradosos.gov/ccsa/pages/search/basic.xhtml'
OBSERVED=json.loads((ROOT/'testing/fixtures/co-optional-navigation-timeout-20261215.json').read_bytes())
ACTUAL=OBSERVED['error']
MATH=dict(name='Association for Women in Mathematics, Inc.',ein='237354959',aliases=['Association For Women In Mathematics Inc','ASSOCIATION OF WOMEN IN MATHEMATICS, INC.'])

def result(org,status,**fields):
    r=c.checker.StateResult(org.organization_name,org.ein,'CO',status,URL)
    r.success=status not in {'Site Not Reachable','Unable to Confirm'}
    for k,v in fields.items():setattr(r,k,v)
    return r

def run(case,*,error=ACTUAL,expired=True,light=None,initial='Not Registered',positive=None):
    org=c.checker.Organization(case['name'],case['ein']);clock=[100.0];calls=[]
    empty=result(org,initial)
    def lookup(page,query_org):
        calls.append((query_org.organization_name,query_org.ein))
        if query_org.ein:
            clock[0]+=3
            return empty
        if positive:
            found=result(query_org,positive,matched_registry_name=org.organization_name,
                         raw_status_text=positive)
            found._cc_co_record_eins={org.ein}
            return found
        clock[0]=STOP.get()+.01 if expired else STOP.get()-1
        return result(query_org,'Site Not Reachable',error=error)
    token=STOP.set(1000)
    try:
        with patch.object(c.time,'monotonic',side_effect=lambda:clock[0]),\
             patch.object(c.checker,'search_co',side_effect=lookup),\
             patch.object(c,'organization_name_variants',return_value=[case['name'],*case.get('aliases',[])]),\
             patch.object(c,'co_api_fallback_result',return_value=None),\
             patch.object(c,'identity_fetch',side_effect=AssertionError('No live source traffic in local gate')):
            if light is None:got=c.search_co_with_name_fallback_core(None,org)
            else:
                with patch.object(c,'co_light_name_fallback',light):got=c.search_co_with_name_fallback_core(None,org)
        assert STOP.get()==1000
        return got,calls
    finally:STOP.reset(token)

class OptionalNavigationBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','9a07edf:registry_snapshot_server.py'],cwd=ROOT).decode('utf8')
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='co_light_name_fallback')
        namespace=dict(c.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'before-co','exec'),namespace)
        old=namespace['co_light_name_fallback'];cls.old=staticmethod(types.FunctionType(old.__code__,c.__dict__))

    def test_actual_math_timeout_is_existing_optional_cutoff(self):
        before,calls_before=run(MATH,light=self.old)
        after,calls_after=run(MATH)
        self.assertEqual(c.public_status(before),'Site Not Reachable')
        self.assertEqual(after.status,'Not Registered');self.assertTrue(after.success)
        self.assertEqual(after.reason_code,'CO_EIN_EMPTY_LIGHT_NAME_LIMIT')
        self.assertEqual(calls_before,calls_after)
        self.assertEqual(len(calls_after),2)
        self.assertEqual(calls_after[0][1],MATH['ein']);self.assertEqual(calls_after[1][1],'')

    def test_real_timeout_before_name_cutoff_is_still_incomplete(self):
        got,_=run(MATH,expired=False)
        self.assertEqual(c.public_status(got),'Site Not Reachable');self.assertFalse(got.success)

    def test_real_source_errors_at_cutoff_are_never_empty_results(self):
        for error in ['CO error: HTTP 403 Forbidden','CO error: malformed response',
                      'CO error: connection reset','Timeout 117ms exceeded.',
                      'CO error: some other failure']:
            with self.subTest(error=error):
                got,_=run(MATH,error=error)
                self.assertEqual(c.public_status(got),'Site Not Reachable');self.assertFalse(got.success)

    def test_incomplete_or_positive_ein_does_not_enter_optional_name_cutoff(self):
        for status in ['Site Not Reachable','Current','Unable to Confirm']:
            got,calls=run(MATH,initial=status)
            self.assertEqual(got.status,status);self.assertEqual(len(calls),1)

    def test_positive_and_adverse_name_matches_are_preserved(self):
        for status in ['Current','Exempt','Suspended','Revoked']:
            got,calls=run(MATH,positive=status)
            before,_=run(MATH,positive=status,light=self.old)
            self.assertEqual(got.status,before.status);self.assertTrue(got.success)
            self.assertEqual(got.matched_registry_name,MATH['name'])
            self.assertEqual(got._cc_co_record_eins,{MATH['ein']})

    def test_possible_name_match_blocks_optional_empty_conclusion(self):
        org=c.checker.Organization(MATH['name'],MATH['ein']);clock=[0.0];count=[0]
        empty=result(org,'Not Registered')
        def lookup(*args):
            count[0]+=1
            if count[0]==1:return result(org,'Current',matched_registry_name='Unconfirmed candidate')
            clock[0]=20.01;return result(org,'Site Not Reachable',error=ACTUAL)
        token=STOP.set(20)
        try:
            with patch.object(c.time,'monotonic',side_effect=lambda:clock[0]),\
                 patch.object(c,'organization_name_variants',return_value=['first','second']),\
                 patch.object(c.checker,'search_co',side_effect=lookup),\
                 patch.object(c,'score_candidate',return_value={'decision':'possible'}):
                got=c.co_light_name_fallback(None,org,empty,org.ein)
            self.assertNotEqual(got.status,'Not Registered')
        finally:STOP.reset(token)

    def test_only_optional_co_function_changes_in_master(self):
        old=ast.parse(subprocess.check_output(['git','show','9a07edf:registry_snapshot_server.py'],cwd=ROOT).decode('utf8'))
        new=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        node=next(n for n in old.body if getattr(n,'name','')=='co_light_name_fallback')
        for i,n in enumerate(new.body):
            if getattr(n,'name','')=='co_light_name_fallback':new.body[i]=node
        self.assertEqual(ast.dump(old),ast.dump(new))

    @unittest.skipUnless(os.getenv('CC_CO_ROSTER500'),'Recorded roster required')
    def test_500_distinct_recorded_organizations_optional_cutoff_and_guards(self):
        roster=json.loads(Path(os.environ['CC_CO_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({r['ein']for r in roster}),500)
        rows=[]
        for case in roster:
            before,queries=run(case,light=self.old);after,new_queries=run(case)
            self.assertEqual(c.public_status(before),'Site Not Reachable')
            self.assertEqual(after.status,'Not Registered');self.assertTrue(after.success)
            self.assertEqual(queries,new_queries)
            early,_=run(case,expired=False);self.assertEqual(c.public_status(early),'Site Not Reachable')
            denied,_=run(case,error='CO error: HTTP 403 Forbidden');self.assertEqual(c.public_status(denied),'Site Not Reachable')
            initial,initial_queries=run(case,initial='Site Not Reachable');self.assertEqual(c.public_status(initial),'Site Not Reachable');self.assertEqual(len(initial_queries),1)
            positive,_=run(case,positive='Current');self.assertEqual(positive.status,'Current');self.assertEqual(positive.matched_registry_name,case['name'])
            rows.append(dict(name=case['name'],ein=case['ein'],paired_queries_equal=True,completed_EIN_retained=True,source_failures_not_negative=True))
        if os.getenv('CC_CO_OPTIONAL_PROOF500'):
            Path(os.environ['CC_CO_OPTIONAL_PROOF500']).write_text(json.dumps(dict(passed=True,state='CO',distinct_organizations=500,
              controlled_cases=3000,live_searches=0,actual_generic_navigation_error=ACTUAL,rows=rows),indent=2))

if __name__=='__main__':unittest.main(verbosity=2)
