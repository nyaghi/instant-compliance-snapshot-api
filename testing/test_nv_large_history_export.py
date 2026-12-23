"""Original live evidence through the signed route and real history PDF export."""
import ast,copy,json,socket,subprocess,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import search_history as history,state_snapshots as snapshots

ROOT=Path(__file__).resolve().parents[1]
CASES=json.loads((ROOT/'testing/fixtures/nv-native-large-first-page-20261223.json').read_bytes())['cases']
LIVE=json.loads((ROOT/'testing/fixtures/nv-live-large-history-20261223.json').read_bytes())

class NevadaLargeHistory(unittest.TestCase):
 def test_three_native_packets_export_complete_exact_receipts_without_claiming_a_full_prefix_scan(self):
  prior=ast.parse(subprocess.check_output(['git','show','380be0f:deployment/search_history.py'],cwd=ROOT).decode())
  node=next(n for n in prior.body if getattr(n,'name','')=='complete_receipt');env=dict(history.__dict__)
  exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-history.py','exec'),env)
  for case in CASES:
   with self.subTest(ein=case['organization']['ein']),tempfile.TemporaryDirectory() as d:
    now=time.time();q=dict(state='NV',operation='search',name=case['query'],exact_above=20)
    rows=[dict(name=r['entityName'],identifier=r['nvBusinessId'],entity_type=r['entityType'],raw_status=r['status']) for r in case['exact']['items']]
    evidence=dict(state='NV',query=q,complete=True,verification_pending=False,total=len(rows),rows=rows,search_mode='EXACT_MATCH',broad_total=case['broad']['totalItemCount'])
    record=dict(state='NV',purpose='registration',ein=case['organization']['ein'],organization_name=case['organization']['name'],issued=now-1,alternate_names=[],completed=[])
    pending=dict(query=q,query_id='original-exact',history_issued_at=now-0.5)
    with self.assertRaisesRegex(ValueError,'NV narrowing'):env['complete_receipt'](record,pending,evidence,now)
    entry=dict(query=q,**history.complete_receipt(record,pending,evidence,now));record['completed']=[entry]
    result=dict(state='NV',ein=record['ein'],status='Not Registered',success=True)
    store=snapshots.SQLiteStore(Path(d)/'history.db');out=history.attach(record,result,store=store,now=now)
    self.assertIn('search_history_url',out);self.assertEqual(out['status'],result['status'])
    doc=history.loaded(out['search_history_url'].split('/')[2],store)[1]
    self.assertEqual(doc['queries'][0]['returned_rows'],len(rows))
    self.assertEqual(doc['queries'][0]['broad_result_count'],case['broad']['totalItemCount'])
    self.assertIn('then Exact Match',history.query_label(q,doc['queries'][0]))
    self.assertTrue(history.render_names_pdf(doc).startswith(b'%PDF'))
    for bad in [True,20,-1,'129038',2147483648]:
     broken=copy.deepcopy(record);broken['completed'][0]['search_receipt']['broad_result_count']=bad
     with self.assertRaises(ValueError):history.manifest(broken,result,{},now)
    broken=copy.deepcopy(record);broken['completed'][0]['search_receipt']['returned_rows']=10001
    with self.assertRaisesRegex(ValueError,'source row count'):history.manifest(broken,result,{},now)

 def test_actual_live_retry_keeps_names_searched_pdf_through_complete_signed_route(self):
  org=LIVE['organization'];owner=('source-test@example.test','source-history-test')
  with tempfile.TemporaryDirectory() as d:
   store=snapshots.SQLiteStore(Path(d)/'history.db');override=snapshots.STORE_OVERRIDE.set(store)
   try:
    with patch.object(snapshots,'STORE',store),patch.object(m,'trial_identity',return_value={'permanent_staging':True,'origin':'https://charityclarity-final-four-29-2.onrender.com'}),patch.object(m,'NY_CONNECTOR_SIGNING_KEY','isolated-source-history-test-key'*3),patch.object(m,'is_verified_internal_passcode',return_value=True),patch.object(socket.socket,'connect',side_effect=OSError('Offline replay')):
     m.PUBLIC_PROFILE_CACHE[org['ein']]=LIVE['ein_profile']
     def call(payload):
      code,out=m.final_four_connector_request(dict(email=owner[0],device_id=owner[1],admin_passcode='isolated-local',**payload),'https://charityclarity-final-four-29-2.onrender.com')
      self.assertEqual(code,200);return out
     start={k:v for k,v in LIVE['start'].items() if k in {'action','state','organization_name','ein','alternate_names','mode','connector_version'}}
     response=call(start)
     for source in LIVE['evidence']:
      self.assertEqual(response['query'],source['query'])
      response=call(dict(action='advance',check_token=response['check_token'],query_id=response['query_id'],evidence=source))
     self.assertEqual(response['phase'],'complete');result=response['result']
     self.assertEqual(result['status'],'Not Registered');self.assertTrue(result['success'])
     self.assertIn('search_history_url',result)
     doc=history.loaded(result['search_history_url'].split('/')[2],store)[1]
     self.assertEqual(history.searched_terms(doc)[0],[e['query']['name'] for e in LIVE['evidence']])
     self.assertTrue(history.render_names_pdf(doc).startswith(b'%PDF'))
   finally:snapshots.STORE_OVERRIDE.reset(override)

if __name__=='__main__':unittest.main()
