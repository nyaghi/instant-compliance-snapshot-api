"""Original public record and both native photos; local replay, not live QA."""
import base64,hashlib,json,socket,subprocess,tempfile,time,types,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as master
from deployment import nv_snapshot_quality as quality,state_snapshots as snapshots

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'testing/fixtures/nv-recovered-choice-original-20261223'
SOURCE=json.loads((FOLDER/'source.json').read_bytes())
OWNER=['local-replay@example.test','local-source-replay']
ORIGIN='https://charityclarity-final-four-29-2.onrender.com'
BASE='192e52d2a2bf841f420669fac3c6b32369c0fe4e'

class RecoveredChoice(unittest.TestCase):
 def run_original(self,finish):
  org=SOURCE['organization']
  with tempfile.TemporaryDirectory() as temporary,ExitStack() as stack:
   store=snapshots.SQLiteStore(str(Path(temporary)/'sources.db'))
   token=snapshots.STORE_OVERRIDE.set(store);self.addCleanup(snapshots.STORE_OVERRIDE.reset,token)
   stack.enter_context(patch.object(snapshots,'STORE',store))
   stack.enter_context(patch.object(socket.socket,'connect',side_effect=OSError('Offline source replay')))
   stack.enter_context(patch.object(master,'trial_identity',return_value=dict(origin=ORIGIN,permanent_staging=True,email=OWNER[0],device=OWNER[1])))
   stack.enter_context(patch.object(master,'NY_CONNECTOR_SIGNING_KEY','isolated-source-replay-key-not-valid-in-a-deployment'*2))
   stack.enter_context(patch.object(master,'is_verified_internal_passcode',return_value=True))
   stack.enter_context(patch.dict(master.PUBLIC_PROFILE_CACHE,{org['ein']:SOURCE['profile']}))
   stack.enter_context(patch.object(quality,'finish',finish))
   def call(payload):
    code,data=master.final_four_connector_request(dict(email=OWNER[0],device_id=OWNER[1],admin_passcode='local',**payload),ORIGIN)
    self.assertEqual(code,200);return data
   response=call(dict(action='start',state='NV',organization_name=org['name'],ein=org['ein'],alternate_names=org['aliases'],mode='standard'))
   recovered=0
   for _ in range(100):
    if response['phase']=='complete':break
    query=response['query'];scope=master.ny_connector_unpack(response['check_token'],*OWNER)
    payload=dict(action='advance',query_id=response['query_id'],check_token=response['check_token'])
    if query['operation']=='search':
     source=next(s for s in SOURCE['searches'] if s['name']==query['name'])
     evidence=dict(state='NV',query=query,complete=True,verification_pending=False,total=source['total'],rows=source['rows'],search_mode=source['mode'],broad_total=source['broad_total'])
    else:
     evidence={**SOURCE['detail'],'query':query}
     recovering=bool(scope.get('nv_pixel_receipt'));recovered+=int(recovering)
     name='clear' if recovering else 'first';raw=(FOLDER/(name+'.png')).read_bytes()
     self.assertEqual(hashlib.sha256(raw).hexdigest(),SOURCE['images'][name])
     payload['state_snapshot']=dict(query=query,source_url=evidence['source_url'],public_text=SOURCE['public_text'],captured_at=time.time(),image=base64.b64encode(raw).decode())
    response=call({**payload,'evidence':evidence})
   self.assertEqual(response['phase'],'complete');self.assertEqual(recovered,1)
   result=response['result'];card=result['identity_review']['candidates'][0]
   self.assertEqual(result['status'],'Unable to Confirm');self.assertEqual(card['identifier'],'NV20201893521')
   self.assertEqual([r['disposition'] for r in result['nv_capture_audit']['details']],['loading_frame','retained'])
   accepted=master.resolve_identity_review(dict(token=result['identity_review']['token'],ein=result['ein'],state='NV',candidate_id=card['id'],action='accept'),*OWNER)
   self.assertEqual(accepted['status'],'Closed / Withdrawn / Canceled')
   if accepted.get('evidence_url'):
    meta,pdf=snapshots.saved_pdf(accepted['evidence_url'].split('/')[-1].split('.')[0],store)
    self.assertEqual(meta['source_sha256'],SOURCE['images']['clear']);self.assertTrue(pdf.startswith(b'%PDF'))
   return card.get('evidence_url'),accepted.get('evidence_url')

 def test_original_recovery_loses_choice_image_before_and_preserves_it_after(self):
  previous=types.ModuleType('previous_nv_quality')
  exec(compile(subprocess.check_output(['git','show',BASE+':deployment/nv_snapshot_quality.py'],cwd=ROOT),'previous_nv_quality.py','exec'),previous.__dict__)
  self.assertEqual(self.run_original(previous.finish),('',''))
  links=self.run_original(quality.finish)
  self.assertTrue(all(str(link).startswith('/state-snapshots/') for link in links))

 def test_wrong_query_cannot_attach_a_recovered_frame(self):
  record=dict(nv_pixel_receipt=dict(query_id='original',identifier='NV20201893521'),completed=[dict(query=dict(operation='detail',identifier='NV20201893521'))])
  self.assertFalse(quality.finish(master,record,dict(query_id='other'),'advance'))

if __name__=='__main__':unittest.main()
