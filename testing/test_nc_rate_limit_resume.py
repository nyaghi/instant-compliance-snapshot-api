"""Signed NC automatic recovery: local models, never live source searches."""
import ast,copy,json,os,socket,subprocess,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c
from deployment import nc_rate_limit_recovery as recovery
from testing import run_final_four_continuation_guardrails as signed

ROOT=Path(__file__).resolve().parents[1]
BASE='bb3cabd'


class RateLimitResume(unittest.TestCase):
    def setUp(self):
        self.t=signed.ContinuationControls('test_all_four_complete_through_signed_master_replay')
        self.t.setUp();self.addCleanup(self.t.doCleanups)
        self.unexpected=[]
        def network(*args,**kwargs):
            self.unexpected.append(True);raise AssertionError('No live source in local validation')
        for name,value in [('trial_identity',{'origin':self.t.origin,'permanent_staging':True}),
                           ('public_profile_for_ein',{})]:
            p=patch.object(c,name,return_value=value);p.start();self.addCleanup(p.stop)
        for obj,name in [(c,'identity_fetch'),(socket.socket,'connect')]:
            p=patch.object(obj,name,side_effect=network);p.start();self.addCleanup(p.stop)
        p=patch.object(c,'enrich_registration_date_sources',return_value=None);p.start();self.addCleanup(p.stop)

    def unpack(self,res):
        return c.ny_connector_unpack(res['check_token'],self.t.auth['email'],self.t.auth['device_id'])

    def start(self,case):
        self.t.orgs['NC']=c.checker.Organization(case['name'],case['ein'])
        code,res=self.t.start('NC',recovery_protocol='nc-fresh-search-v1',alternate_names=case.get('aliases',[]))
        self.assertEqual(code,200);self.assertEqual(res['phase'],'search');return res

    def empty(self,res):
        q=res['query'];self.assertEqual(q['operation'],'search')
        code,nxt=self.t.advance(res,evidence={'state':'NC','query':q,'complete':True,
          'verification_pending':False,'search_mode':q.get('search_mode','STARTS_WITH'),'rows':[],'total':0})
        self.assertEqual(code,200);return nxt

    def fail(self,res,**changes):
        code,nxt=self.t.request({'action':'fail','check_token':res['check_token'],
          'query_id':res['query_id'],'reason':recovery.REASON,**changes})
        return code,nxt

    def exercise(self,case):
        res=self.start(case);queries=[]
        # Preserve an actual completed query whenever the existing plan has another.
        first=copy.deepcopy(res['query']);after=self.empty(res)
        if after['phase']=='search':
            queries.append(first);res=after
        else:res=self.start(case)
        before=self.unpack(res);code,paused=self.fail(res)
        self.assertEqual(code,200);self.assertEqual(paused['phase'],'search')
        retained=self.unpack(paused)
        self.assertEqual(paused['query'],res['query'])
        self.assertNotEqual(paused['query_id'],res['query_id'])
        for field in ['issued','expires','completed','organization_name','ein','alternate_names','device','email']:
            self.assertEqual(retained[field],before[field],field)
        self.assertEqual(paused['recovery']['pause_ms'],30000)
        code,exhausted=self.fail(paused)
        self.assertEqual(code,200);self.assertEqual(exhausted['phase'],'complete')
        self.assertFalse(exhausted['result']['success'])
        self.assertEqual(exhausted['result']['status'],'Site Not Reachable')
        self.assertTrue(exhausted['result']['nc_automatic_recovery']['exhausted'])
        # A different normal recovery outcome completes only through the master.
        res=paused
        for _ in range(50):
            if res['phase']!='search':break
            queries.append(copy.deepcopy(res['query']));res=self.empty(res)
        self.assertEqual(res['phase'],'complete');self.assertTrue(res['result']['success'])
        self.assertEqual(res['result']['status'],'Not Registered')
        self.assertEqual(len(queries),len({json.dumps(q,sort_keys=True)for q in queries}))
        self.assertFalse(self.unexpected)
        return dict(ein=case['ein'],name=case['name'],retained_queries=len(before['completed']),
          source_queries_after_recovery=len(queries)-len(before['completed']),
          deadline_unchanged=True,recovered_status=res['result']['status'],
          exhausted_status=exhausted['result']['status'],live_searches=0)

    def test_reported_documentary_resumes_fourth_query_and_retains_first_three(self):
        case={'name':'International Documentary Association, Inc.','ein':'953911227',
          'aliases':['INTERNATIONAL DOCUMENTARY FOUNDATION','INTERNATIONAL DOCUMENTARY ASSOCIATION']}
        res=self.start(case)
        for expected in [case['name'],'INTERNATIONAL DOCUMENTARY ASSOCIATION','INTERNATIONAL DOCUMENTARY FOUNDATION']:
            self.assertEqual(res['query']['name'],expected);res=self.empty(res)
        self.assertEqual(res['query']['name'],'Documentary');before=self.unpack(res)
        _,paused=self.fail(res);self.assertEqual(self.unpack(paused)['completed'],before['completed'])
        final=self.empty(paused);self.assertEqual(final['phase'],'complete')
        self.assertEqual(final['result']['status'],'Not Registered')

    def test_invalid_scope_reason_query_deadline_and_repeat_cannot_admit_recovery(self):
        base={'state':'NC','mode':'standard','recovery_protocol':'nc-fresh-search-v1','issued':0,'expires':300,
          'pending':{'query_id':'query1','query':{'state':'NC','operation':'search','name':'Documentary'}},'completed':[]}
        payload={'reason':recovery.REASON,'query_id':'query1'}
        for changes,pc in [({'state':'NV'},{}),({'mode':'sales'},{}),({'expires':100},{}),
          ({'nc_search_recovery':{'attempt':1}},{}),({'nc_specific_name_recovery':{'attempt':1}},{}),
          ({'pending':None},{}),({},{'query_id':'stale'}),({},{'reason':'NY_CONNECTOR_TAB_READY_TIMEOUT'}),
          ({'pending':{'query_id':'query1','query':{'state':'NC','operation':'detail'}}},{}),
          ({'recovery_protocol':None},{})]:
            rec={**copy.deepcopy(base),**changes};old=copy.deepcopy(rec)
            self.assertIsNone(recovery.authorize(c,rec,{**payload,**pc},20));self.assertEqual(rec,old)
        case={'name':'International Documentary Association, Inc.','ein':'953911227'}
        res=self.start(case)
        self.assertEqual(self.fail(res,device_id='different-device')[0],410)
        self.assertEqual(self.fail(res,check_token=res['check_token']+'tamper')[0],410)

    def test_scope_preserves_all_master_functions_except_failure_replay_and_endpoint(self):
        old=ast.parse(subprocess.check_output(['git','show',BASE+':registry_snapshot_server.py'],cwd=ROOT).decode('utf8'))
        new=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        allowed={'final_four_connector_failure','final_four_connector_advance','final_four_connector_request'}
        prior={n.name:n for n in old.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        for i,n in enumerate(new.body):
            if getattr(n,'name',None) in allowed:new.body[i]=prior[n.name]
        self.assertEqual(ast.dump(old),ast.dump(new))

    @unittest.skipUnless(os.getenv('CC_NC_ROSTER500'),'Actual recorded roster required')
    def test_500_distinct_recorded_organizations(self):
        cases=json.loads(Path(os.environ['CC_NC_ROSTER500']).read_bytes())
        self.assertEqual(len(cases),500);self.assertEqual(len({r['ein']for r in cases}),500)
        rows=[self.exercise(case)for case in cases]
        if os.getenv('CC_NC_RESUME_PROOF500'):
            Path(os.environ['CC_NC_RESUME_PROOF500']).write_text(json.dumps(dict(passed=True,state='NC',
              distinct_organizations=500,controlled_recovery_outcomes=1000,live_searches=0,
              unmodeled_network_attempts=0,rows=rows),indent=2))


if __name__=='__main__':unittest.main(verbosity=2)
