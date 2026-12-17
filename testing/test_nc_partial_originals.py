"""Signed NC partial-review profile originals; 500 recorded inputs, no network."""
import ast,base64,copy,io,json,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from testing import test_nc_incomplete_review as prior
from deployment import state_snapshots as ss
c,review=prior.c,prior.review

class Originals(prior.IncompleteReview):
 test_only_endpoint_and_identity_resolution_changed_in_master=None
 test_500_recorded_orgs_confirmation_pending_default_reject_and_undo=None

 def setUp(self):
  super().setUp();self.temp=tempfile.TemporaryDirectory(prefix='cc-nc-originals-');self.addCleanup(self.temp.cleanup)
  self.store=ss.SQLiteStore(str(Path(self.temp.name)/'images.sqlite'));p=patch.object(ss,'STORE',self.store);p.start();self.addCleanup(p.stop)

 def begin(self,case,kind='pending',flag=True):
  self.t.orgs['NC']=c.checker.Organization(case['name'],case['ein'])
  args=dict(alternate_names=case.get('aliases',[]))
  if flag:args['nc_partial_originals_protocol']='nc-partial-originals-v1'
  code,res=self.t.start('NC',**args);self.assertEqual(code,200)
  rows=[{'CSL Legal Name':case['name'],'CSL Type':'In-Process' if kind=='pending' else 'Charitable Organization',
    'Status':'In-Process' if kind=='pending' else 'Current Active','License':'' if kind=='pending' else 'SL'+str(900001+i),
    'Expiration Date':'','profile_url':'https://www.sosnc.gov/online_services/search/charities_profile/'+str(90000001+i)} for i in range(3)]
  part=dict(schema=1,state='NC',query=res['query'],complete=False,verification_pending=False,displayed_total=2,rows=rows,source_url=review.RESULTS)
  original=self.unpack(res)
  code,plan=self.t.request(dict(action='fail',check_token=res['check_token'],query_id=res['query_id'],reason=review.REASON,nc_partial_candidates=part))
  self.assertEqual(code,200);return plan,original

 def source(self,plan,case):
  q=plan['query'];fields={'Name':case['name'],'Status':'In-Process','Registration #':'','Expiration Date':'',
   'Last Application Date':'12/01/2026','Street':'','City':'','State':'','Zip':'','profile_url':q['url']}
  evidence=dict(query=q,complete=True,fields=fields,source_url=q['url'])
  image=Image.new('RGB',(800,600),'white');draw=ImageDraw.Draw(image);draw.text((20,20),case['name'],fill='black');draw.text((20,50),q['identifier']+' In-Process',fill='black');raw=io.BytesIO();image.save(raw,'JPEG')
  snapshot=dict(query=q,source_url=q['url'],captured_at=time.time(),public_text=case['name']+'\nIn-Process\n'+q['identifier'],image=base64.b64encode(raw.getvalue()).decode())
  return evidence,snapshot

 def exercise_originals(self,case):
  plan,original=self.begin(case);self.assertEqual(plan['phase'],'search');seen=[]
  for _ in range(3):
   current=self.unpack(plan);self.assertEqual(current['completed'],original['completed']);self.assertEqual(current['expires'],original['expires'])
   self.assertFalse(current['nc_partial_originals']['partial']['complete']);self.assertEqual(plan['query']['operation'],'detail');self.assertEqual(plan['query']['history'],'profile')
   seen.append(plan['query']['identifier']);evidence,snapshot=self.source(plan,case)
   code,plan=self.t.advance(plan,evidence=evidence,state_snapshot=snapshot);self.assertEqual(code,200)
  self.assertEqual(plan['phase'],'complete');data=plan['result'];self.assertEqual(data['status'],'Unable to Confirm');self.assertFalse(data['success'])
  self.assertFalse(data['identity_review']['search_complete']);self.assertEqual(data['nc_candidate_originals']['saved'],3)
  candidates=data['identity_review']['candidates'];self.assertEqual({r['identifier'] for r in candidates},set(seen));self.assertTrue(all(r.get('evidence_url') for r in candidates));self.assertEqual(len({r['evidence_url'] for r in candidates}),3)
  accepted=self.decide(data,'accept',0);self.assertEqual(accepted['status'],'Pending');self.assertFalse(accepted['nc_incomplete_source']['search_complete']);self.assertTrue(accepted.get('evidence_url') or accepted['identity_review']['candidates'][0].get('evidence_url'))
  other=self.decide(accepted,'reject',1);self.assertEqual(other['status'],'Pending');self.assertEqual(other['identity_review']['candidates'][1]['decision'],'reject');self.assertNotIn('implicit_decision',other['identity_review']['candidates'][1])
  cleared=self.decide(other,'clear',0);self.assertEqual(cleared['status'],'Unable to Confirm')
  final=data
  for i in range(3):final=self.decide(final,'reject',i)
  self.assertEqual(final['status'],'Unable to Confirm');self.assertNotEqual(final['status'],'Not Registered');self.assertFalse(self.unexpected)

 def test_500_distinct_recorded_inputs_profiles_originals_signed_decisions(self):
  cases=json.loads(Path(os.environ['CC_NC_ROSTER500']).read_bytes());self.assertEqual(len(cases),500);self.assertEqual(len({r['ein'] for r in cases}),500)
  for case in cases:self.exercise_originals(case)

 def test_changed_profile_identity_status_date_query_or_capture_cannot_become_original(self):
  case={'name':'International Horn Society','ein':'930773613'}
  for field,value in [('Name','Unrelated Organization'),('Registration #','SL999999'),('Status','Withdrawn'),('Expiration Date','01/01/2027'),('profile_url','https://www.sosnc.gov/online_services/search/charities_profile/99999999')]:
   plan,_=self.begin(case);evidence,snapshot=self.source(plan,case);evidence['fields'][field]=value
   code,_=self.t.advance(plan,evidence=evidence,state_snapshot=snapshot);self.assertEqual(code,409)
  plan,_=self.begin(case);evidence,snapshot=self.source(plan,case)
  code,_=self.t.request(dict(action='advance',query_id='stale',check_token=plan['check_token'],evidence=evidence,state_snapshot=snapshot));self.assertEqual(code,409)
  code,_=self.t.request(dict(action='advance',query_id=plan['query_id'],check_token=plan['check_token'],evidence=evidence,state_snapshot=snapshot,device_id='wrong-device'));self.assertEqual(code,410)

 def test_optional_timeout_or_expiry_retains_incomplete_review_without_negative_or_new_search(self):
  case={'name':'International Horn Society','ein':'930773613'}
  plan,_=self.begin(case)
  code,result=self.t.request(dict(action='fail',check_token=plan['check_token'],query_id=plan['query_id'],reason='NY_CONNECTOR_TIMEOUT'));self.assertEqual(code,200);self.assertEqual(result['phase'],'complete');self.assertEqual(result['result']['status'],'Unable to Confirm');self.assertFalse(result['result']['identity_review']['search_complete'])
  plan,_=self.begin(case);record=self.unpack(plan);record['nc_partial_originals']['deadline']=time.time()-1;plan['check_token']=c.ny_connector_pack(record);evidence,snapshot=self.source(plan,case)
  code,result=self.t.advance(plan,evidence=evidence,state_snapshot=snapshot);self.assertEqual(code,200);self.assertEqual(result['result']['nc_candidate_originals']['saved'],0)
  legacy,_=self.begin(case,flag=False);self.assertEqual(legacy['phase'],'complete');self.assertFalse(legacy['result']['identity_review']['search_complete'])

 def test_wrong_original_query_url_age_or_visible_identity_is_not_archived(self):
  case={'name':'International Horn Society','ein':'930773613'}
  for field,value in [('source_url','https://example.invalid'),('query',{'state':'NC','operation':'detail','identifier':'NCAPP-99999999'}),('captured_at',0),('public_text','Unrelated Entity')]:
   plan,_=self.begin(case);evidence,snapshot=self.source(plan,case);snapshot[field]=value
   code,plan=self.t.advance(plan,evidence=evidence,state_snapshot=snapshot);self.assertEqual(code,200)
   self.assertEqual(self.unpack(plan).get('source_snapshots',[]),[])

 def test_master_scope_only_NC_endpoint_differs_from_ZO(self):
  import subprocess
  root=Path(__file__).resolve().parents[1]
  prior=ast.parse(subprocess.check_output(['git','show','71c3de7:registry_snapshot_server.py'],cwd=root).decode('utf8'));now=ast.parse((root/'registry_snapshot_server.py').read_text(encoding='utf8'))
  nodes={n.name:n for n in prior.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
  for i,n in enumerate(now.body):
   if getattr(n,'name',None)=='final_four_connector_request':now.body[i]=nodes[n.name]
  self.assertEqual(ast.dump(prior),ast.dump(now))

if __name__=='__main__':unittest.main(verbosity=2)
