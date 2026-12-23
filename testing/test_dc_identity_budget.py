"""Original DC source packets; optional-read stalls are modeled controls only."""
import copy,json,socket,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as master
from deployment import dc_boss_discovery as dc
from deployment import state_snapshots as snapshots

CASES=json.loads((Path(__file__).parent/'fixtures/dc-live-identity-budget-20261223.json').read_bytes())['cases']
OWNER=['local-replay@example.test','local-source-replay']

class IdentityBudget(unittest.TestCase):
 def test_other_states_keep_their_original_identity_deadline(self):
  for state in ['AL','NC','NV','TN']:
   with self.subTest(state=state),patch.object(master,'nc_prepare_foreign_evidence'),patch.object(master,'licensed_charity_identity',return_value='rejected') as evaluate:
    deadline=time.monotonic()+10
    master.select_licensed_charity(master.checker.Organization('Independent deadline control','123456789'),[{'name':'Other entity','identifier':'control'}],state,deadline)
    self.assertEqual(evaluate.call_args.args[-1],deadline)
 def test_every_original_candidate_is_evaluated_without_extending_outer_allowance(self):
  for case in CASES:
   with self.subTest(cohort_number=case['cohort_number']),tempfile.TemporaryDirectory() as folder:
    store=snapshots.SQLiteStore(str(Path(folder)/'sources.db'))
    with patch.object(master,'trial_identity',return_value={'origin':'local'}),patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-control-only-signature-key'*3),patch.object(socket.socket,'connect',side_effect=OSError('Offline source replay')):
     original=case['search']['request']
     started=dc.start(master,case['entered'],OWNER)
     scope=master.identity_review_unpack(started['token'],*OWNER)
     for key in ['issued','source_expires','expires']:scope[key]-=50
     started['request']['issued_at']-=50;started['request']['expires_at']-=50
     def rebase(value,request):
      result=copy.deepcopy(value);delta=request['issued_at']-result['request']['issued_at'];result['request']=request
      for key in ['receipts','details']:
       for row in result.get(key,[]):
        for field in ['submitted_at','completed_at','observed_at']:
         if field in row:row[field]+=delta
      return result
     prepared=dc.prepare_details(master,scope,rebase(case['search'],started['request']),store=store)
     scope=master.identity_review_unpack(prepared['token'],*OWNER)
     tick=[100.0];evaluated=[];real_identity=master.licensed_charity_identity
     def stalled_address(*args,deadline,**kwargs):
      self.assertGreaterEqual(deadline,tick[0]);tick[0]=deadline
      return {'decision':'unavailable','basis':'Modeled unavailable optional corroboration.'}
     def identity(org,row,state,deadline):
      evaluated.append(row['identifier']);return real_identity(org,row,state,deadline)
     with patch.object(master.time,'monotonic',side_effect=lambda:tick[0]),patch.object(master,'reconciled_registry_address',side_effect=stalled_address),patch.object(master,'licensed_charity_foreign_ein',return_value={}),patch.object(master,'licensed_charity_street_evidence',return_value={}),patch.object(master,'licensed_charity_identity',side_effect=identity):
      result=dc.finish_inspection(master,scope,rebase(case['inspection'],prepared['request']),store=store)
     self.assertEqual(evaluated,[r['licenseNumber'] for r in scope['targets']])
     self.assertLess(tick[0],110.0)
     self.assertIn(result['phase'],{'capture','complete'})
     self.assertNotEqual(result['result']['status'],'Not Registered')
     # Optional-read failure cannot turn a partial-name affiliate into proof.
     for row in (master.identity_review_unpack(result['token'],*OWNER).get('review_context') or {}).get('records',[]) if result['phase']=='capture' else []:
      if row.get('match',{}).get('decision')=='possible':self.assertNotEqual(row.get('_identity_outcome'),'accepted')

if __name__=='__main__':unittest.main()
