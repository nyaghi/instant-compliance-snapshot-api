"""Bound each NC profile availability note to signed observed choices."""
import json,os,time
from pathlib import Path
from testing import test_nc_partial_originals as prior
from deployment import nc_partial_originals as originals

class Availability(prior.Originals):
 def test_500_distinct_recorded_inputs_profiles_originals_signed_decisions(self):
  cases=json.loads(Path(os.environ['CC_NC_ROSTER500']).read_bytes())
  self.assertEqual(len(cases),500);self.assertEqual(len({r['ein']for r in cases}),500)
  for case in cases:
   self.exercise_originals(case)
   plan,_=self.begin(case)
   for _ in range(2):
    evidence,snapshot=self.source(plan,case);code,plan=self.t.advance(plan,evidence=evidence,state_snapshot=snapshot);self.assertEqual(code,200)
   last=plan['query']
   code,done=self.t.request(dict(action='fail',query_id=plan['query_id'],check_token=plan['check_token'],reason='NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR',candidate_identifier='unrelated'))
   self.assertEqual(code,200);data=done['result'];checks=data['nc_incomplete_source']['profile_checks']
   self.assertEqual([r['status']for r in checks],['read','read','unavailable'])
   self.assertEqual([r['snapshot_available']for r in checks],[True,True,False])
   self.assertEqual(checks[-1],dict(identifier=last['identifier'],source_url=last['url'],status='unavailable',reason='source_error',snapshot_available=False))
   self.assertFalse(data['identity_review']['search_complete']);self.assertEqual(data['status'],'Unable to Confirm')
   accepted=self.decide(data,'accept',0);self.assertEqual(accepted['status'],'Pending');self.assertEqual(accepted['nc_incomplete_source']['profile_checks'],checks)
   rejected=self.decide(accepted,'reject',2);self.assertEqual(rejected['nc_incomplete_source']['profile_checks'],checks);self.assertEqual(rejected['status'],'Pending')
   cleared=self.decide(rejected,'clear',0);self.assertEqual(cleared['status'],'Unable to Confirm');self.assertEqual(cleared['nc_incomplete_source']['profile_checks'],checks)
   for i in range(3):data=self.decide(data,'reject',i)
   self.assertEqual(data['status'],'Unable to Confirm');self.assertFalse(data['identity_review']['search_complete']);self.assertFalse(self.unexpected)

 def test_unread_timeout_and_missing_image_have_distinct_truthful_notes(self):
  case={'name':'International Horn Society','ein':'930773613'}
  for reason,expected in [('NY_CONNECTOR_TIMEOUT','time_limit'),('unexpected untrusted text','unavailable')]:
   plan,_=self.begin(case)
   code,result=self.t.request(dict(action='fail',query_id=plan['query_id'],check_token=plan['check_token'],reason=reason));self.assertEqual(code,200)
   checks=result['result']['nc_incomplete_source']['profile_checks'];self.assertEqual(checks[0]['reason'],expected);self.assertEqual([x['status']for x in checks],['unavailable','not_read','not_read'])
   self.assertNotIn(reason,json.dumps(checks))
  plan,_=self.begin(case);evidence,snapshot=self.source(plan,case);snapshot['captured_at']=0
  code,plan=self.t.advance(plan,evidence=evidence,state_snapshot=snapshot);self.assertEqual(code,200)
  code,result=self.t.request(dict(action='fail',query_id=plan['query_id'],check_token=plan['check_token'],reason='NY_CONNECTOR_TIMEOUT'))
  first=result['result']['nc_incomplete_source']['profile_checks'][0];self.assertEqual(first['status'],'read');self.assertFalse(first['snapshot_available'])
  plan,_=self.begin(case);record=self.unpack(plan);record['nc_partial_originals']['deadline']=time.time()-1;plan['check_token']=prior.c.ny_connector_pack(record)
  code,result=self.t.request(dict(action='fail',query_id=plan['query_id'],check_token=plan['check_token'],reason='NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR'))
  self.assertEqual(code,200);self.assertEqual(result['result']['nc_incomplete_source']['profile_checks'][0]['reason'],'time_limit')

if __name__=='__main__':
 import unittest
 unittest.main(verbosity=2)
