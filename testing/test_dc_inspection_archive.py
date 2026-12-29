"""Original reported source through master selection and late snapshot archive."""
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
import json,time,base64,hashlib,socket,tempfile,unittest
import registry_snapshot_server as m
from deployment import dc_boss_discovery as dc,dc_boss_evidence as evidence,state_snapshots as ss
FIX=Path(__file__).parent/'fixtures/dc-inspection-cache-20261229'

class InspectionArchive(unittest.TestCase):
 def test_reported_selected_license_keeps_status_and_original_source_after_late_ack(self):
  case=json.loads((FIX/'reported-master.json').read_bytes());search=case['search'];detail=case['inspection'];q=search['request'];owner=['source@example.test','offline-device']
  raw_profile=(FIX/case['profile_file']).read_bytes();self.assertEqual(hashlib.sha256(raw_profile).hexdigest(),case['profile_sha256']);profile=json.loads(raw_profile)
  scope=dict(kind=dc.KIND,id=q['run_id'],ein=q['ein'],name=q['name'],alternate_names=case['alternate_names'],terms=q['terms'],issued=q['issued_at'],source_expires=q['expires_at'],expires=q['issued_at']+dc.TOKEN_SECONDS,owner=owner,version=m.APP_VERSION)
  clock=max([r['completed_at']for r in search['receipts']]+[r['observed_at']for r in detail['details']])+1
  def fetch(url,*a,**k):
   if url=='https://projects.propublica.org/nonprofits/api/v2/organizations/'+q['ein']+'.json':return raw_profile
   raise OSError('No independent captured source for this URL')
  with tempfile.TemporaryDirectory()as td,ExitStack()as stack:
   store=ss.SQLiteStore(Path(td)/'source.sqlite')
   for obj,key,value in [(m,'identity_fetch',fetch),(m,'public_profile_for_ein',lambda target:profile if m.canonical_ein_digits(target)==q['ein']else{}),(m,'NY_CONNECTOR_SIGNING_KEY','offline-source-binding-only-key-'*3),(m,'trial_identity',lambda:{'permanent_staging':True}),(m,'log_event',lambda *a,**k:None)]:stack.enter_context(patch.object(obj,key,value))
   stack.enter_context(patch.object(socket.socket,'connect',side_effect=AssertionError('Offline source replay')))
   stack.enter_context(patch.object(time,'time',return_value=clock));stack.enter_context(patch.dict(m.PUBLIC_PROFILE_CACHE,{},clear=True));stack.enter_context(patch.dict(m.IDENTITY_SOURCE_CACHE,{},clear=True))
   token=ss.STORE_OVERRIDE.set(store);stack.callback(ss.STORE_OVERRIDE.reset,token)
   prepared=dc.handle(m,dict(action='dc-boss-search',token=m.identity_review_pack(scope),outcome=search),owner,store=store);self.assertEqual(prepared['phase'],'inspect')
   prepared=dc.handle(m,dict(action='dc-boss-finish',token=prepared['token'],outcome=detail),owner,store=store);self.assertEqual(prepared['phase'],'capture')
   before=prepared['result'];self.assertEqual(before['status'],case['expected']['status']);self.assertEqual(before['matched_registry_identifier'],case['expected']['matched_registry_identifier']);self.assertFalse(before.get('evidence_url'))
   request=next(r for r in prepared['requests']if r['identifier']==case['expected']['matched_registry_identifier']);raw=(FIX/case['native_image']).read_bytes()
   url='https://boss.dc.gov/licensing/license-details';fields=evidence.fields(url,case['native_text'],request);self.assertTrue(fields)
   payload=dict(ok=True,request=request,url=url,public_text=case['native_text'],source_fields=fields,captured_at=clock,image=base64.b64encode(raw).decode())
   with patch.object(time,'time',return_value=max(clock,q['issued_at']+92)):
    with self.assertRaises(ValueError):dc.handle(m,dict(action='dc-boss-capture',token=prepared['token'],completions=[dict(payload,captured_at=request['expires_at']+1)]),owner,store=store)
    result=dc.handle(m,dict(action='dc-boss-capture',token=prepared['token'],completions=[payload]),owner,store=store)['result']
   self.assertEqual((result['status'],result['matched_registry_identifier']),(before['status'],before['matched_registry_identifier']));self.assertTrue(result['evidence_url'])
   meta,original,_=store.load(result['evidence_url'].split('/')[-1][:-4]);self.assertEqual(original,raw);self.assertEqual(meta['source_sha256'],hashlib.sha256(raw).hexdigest())

if __name__=='__main__':unittest.main()
