"""Query-bound incomplete NC cards, signed choices and the requested defaults."""
import ast,copy,json,os,subprocess,unittest
from datetime import date
from unittest.mock import patch
from pathlib import Path
from testing.test_nc_rate_limit_resume import RateLimitResume,c
from deployment import nc_incomplete_review as review

ROOT=Path(__file__).resolve().parents[1]
BASE='35878a6'


class IncompleteReview(RateLimitResume):
    # Reuse only the guarded signed-request harness, not its earlier release tests.
    test_500_distinct_recorded_organizations=None
    test_invalid_scope_reason_query_deadline_and_repeat_cannot_admit_recovery=None
    test_reported_documentary_resumes_fourth_query_and_retains_first_three=None
    test_scope_preserves_all_master_functions_except_failure_replay_and_endpoint=None

    def setUp(self):
        super().setUp()
        # The inherited source harness pins September; signed review lifetimes
        # must use today's actual calendar alongside their actual epoch clock.
        p=patch.object(c,'date',date);p.start();self.addCleanup(p.stop)

    def partial(self,case,kind='pending'):
        res=self.start(case);q=res['query'];rows=[]
        for i in range(3):
            rows.append({'CSL Legal Name':case['name'],'CSL Type':'In-Process'if kind=='pending'else'Charitable Organization',
              'Status':'In-Process'if kind=='pending'else'Current Active','License':''if kind=='pending'else'SL'+str(900001+i),
              'Expiration Date':'','profile_url':'https://www.sosnc.gov/online_services/search/charities_profile/'+str(90000001+i)})
        part=dict(schema=1,state='NC',query=q,complete=False,verification_pending=False,
                  displayed_total=2,rows=rows,source_url=review.RESULTS)
        return res,part

    def handoff(self,res,part):
        code,result=self.t.request(dict(action='fail',check_token=res['check_token'],query_id=res['query_id'],
                                   reason=review.REASON,nc_partial_candidates=part))
        self.assertEqual(code,200);self.assertEqual(result['phase'],'complete');return result['result']

    def decide(self,data,action,index=0):
        candidate=data['identity_review']['candidates'][index]
        return c.resolve_identity_review(dict(token=data['identity_review']['token'],ein=data['ein'],state='NC',
          candidate_id=candidate['id'],action=action),self.t.auth['email'],self.t.auth['device_id'])

    def check_case(self,case):
        result=[]
        for kind,expected in [('pending','Pending'),('missing','Delinquent')]:
            res,part=self.partial(case,kind);data=self.handoff(res,part)
            self.assertEqual(data['status'],'Unable to Confirm');self.assertFalse(data['success'])
            self.assertTrue(data['confirmation_required']);self.assertFalse(data['identity_review']['search_complete'])
            self.assertEqual(len(data['identity_review']['candidates']),3)
            accepted=self.decide(data,'accept',1)
            self.assertEqual(accepted['status'],expected);self.assertTrue(accepted['success'])
            self.assertEqual(accepted['matched_registry_identifier'],data['identity_review']['candidates'][1]['identifier'])
            self.assertFalse(accepted['nc_incomplete_source']['search_complete'])
            self.assertEqual(accepted['computed_due_date'],'')
            if kind=='missing':
                self.assertEqual(accepted['classification_basis'],'conservative_incomplete_filing_information')
                self.assertIn('Filing information is insufficient',accepted['comments'])
            undone=self.decide(accepted,'clear',1)
            self.assertEqual(undone['status'],'Unable to Confirm');self.assertTrue(undone['confirmation_required'])
            rejected=data
            for i in range(3):rejected=self.decide(rejected,'reject',i)
            self.assertEqual(rejected['status'],'Unable to Confirm');self.assertFalse(rejected['success'])
            self.assertNotEqual(rejected['status'],'Not Registered')
            result.append(expected)
        self.assertFalse(self.unexpected)
        return dict(ein=case['ein'],name=case['name'],confirmed_outcomes=result,
          rejected_all='Unable to Confirm',search_complete_after_confirmation=False,live_searches=0)

    def test_observed_horn_cards_offer_three_choices_and_confirm_pending(self):
        case={'name':'International Horn Society','ein':'930773613','aliases':['International Horn Society']}
        res=self.start(case);part=json.loads((ROOT/'testing/fixtures/nc-horn-incomplete-review-20261215.json').read_bytes())
        self.assertEqual(res['query'],part['query'])
        data=self.handoff(res,part)
        self.assertEqual({r['identifier']for r in data['identity_review']['candidates']},
                         {'NCAPP-19485467','NCAPP-19710710','NCAPP-21017851'})
        chosen=self.decide(data,'accept',1)
        self.assertEqual(chosen['status'],'Pending');self.assertEqual(chosen['raw_status_text'],'In-Process')
        self.assertIn('Not all North Carolina results could be verified.',chosen['comments'])
        self.assertIn('This status uses the record you confirmed.',chosen['comments'])
        self.assertNotIn('result count',chosen['comments'])

    def test_missing_information_default_requires_a_confirmed_record(self):
        self.check_case({'name':'International Documentary Association, Inc.','ein':'953911227','aliases':[]})

    def test_wrong_query_schema_mode_origin_duplicates_and_unrelated_cards_are_not_handoffs(self):
        case={'name':'International Horn Society','ein':'930773613'};res,part=self.partial(case)
        variants=[dict(part,complete=True),dict(part,query={**part['query'],'name':'Wrong name'}),
          dict(part,source_url='https://example.com/'),dict(part,verification_pending=True),
          dict(part,displayed_total=3),dict(part,state='NV'),dict(part,rows=[]),
          dict(part,rows=[part['rows'][0]]*3),dict(part,schema=2)]
        other=copy.deepcopy(part)
        for row in other['rows']:row['CSL Legal Name']='Unrelated Entity Under Different Name'
        variants.append(other)
        for bad in variants:
            data=self.handoff(res,bad)
            self.assertFalse((data.get('identity_review')or{}).get('candidates'))
            self.assertFalse(data['success'])
        data=self.handoff(res,part)
        with self.assertRaises(ValueError):
            c.resolve_identity_review(dict(token=data['identity_review']['token']+'bad',ein=data['ein'],state='NC',
              candidate_id=data['identity_review']['candidates'][0]['id'],action='accept'),self.t.auth['email'],self.t.auth['device_id'])
        with self.assertRaises(ValueError):
            c.resolve_identity_review(dict(token=data['identity_review']['token'],ein=data['ein'],state='NC',
              candidate_id=data['identity_review']['candidates'][0]['id'],action='accept'),self.t.auth['email'],'another-device')

    def test_ordinary_failure_without_observed_candidates_is_unchanged(self):
        res,part=self.partial({'name':'International Horn Society','ein':'930773613'})
        for reason in ['NY_CONNECTOR_NC_RATE_LIMITED','NY_CONNECTOR_TAB_READY_TIMEOUT','NY_CONNECTOR_VERIFICATION_REQUIRED']:
            record=self.unpack(res)
            self.assertIsNone(review.from_failure(c,record,{'query_id':res['query_id'],'reason':reason,'nc_partial_candidates':part}))

    def test_explicit_exemption_and_adverse_statuses_do_not_use_the_missing_information_default(self):
        for status in ['Exempt','Suspended','Revoked','Failed to Renew','Closed / Withdrawn / Canceled']:
            self.assertEqual(review.policy_status({'raw_status':status,'status':status,'expiration':None}),
                             (status,'state_record'))
        self.assertEqual(review.policy_status({'raw_status':'In-Process','status':'Unable to Confirm','expiration':None}),
                         ('Pending','state_reported_in_process'))

    def test_only_endpoint_and_identity_resolution_changed_in_master(self):
        old=ast.parse(subprocess.check_output(['git','show',BASE+':registry_snapshot_server.py'],cwd=ROOT).decode('utf8'))
        new=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        prior={n.name:n for n in old.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        for i,n in enumerate(new.body):
            if getattr(n,'name',None)in{'final_four_connector_request','resolve_identity_review'}:new.body[i]=prior[n.name]
        self.assertEqual(ast.dump(old),ast.dump(new))

    @unittest.skipUnless(os.getenv('CC_NC_ROSTER500'),'Recorded roster required')
    def test_500_recorded_orgs_confirmation_pending_default_reject_and_undo(self):
        cases=json.loads(Path(os.environ['CC_NC_ROSTER500']).read_bytes());self.assertEqual(len(cases),500)
        self.assertEqual(len({r['ein']for r in cases}),500)
        rows=[self.check_case(case)for case in cases]
        if os.getenv('CC_NC_INCOMPLETE_PROOF500'):
            Path(os.environ['CC_NC_INCOMPLETE_PROOF500']).write_text(json.dumps(dict(passed=True,state='NC',
              distinct_organizations=500,controlled_signed_decision_paths=5000,live_searches=0,
              unexpected_network_attempts=len(self.unexpected),rows=rows),indent=2))


if __name__=='__main__':unittest.main(verbosity=2)
