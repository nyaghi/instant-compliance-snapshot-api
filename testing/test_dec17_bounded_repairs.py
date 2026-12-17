"""500 recorded inputs per changed state, controlled source conditions; no live requests."""
import ast,base64,copy,io,json,os,socket,tempfile,time,types,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import dc_boss_discovery as dc,ok_first_pass as ok,state_snapshots as ss
from PIL import Image,ImageDraw

ROSTER=json.loads(Path(os.environ['CC_REPAIR_ROSTER']).read_text())
ROOT=Path(__file__).resolve().parents[1]
class Repairs(unittest.TestCase):
 def setUp(self):
  self.guard=patch.object(socket.socket,'connect',side_effect=AssertionError('No network in local validation'));self.guard.start();self.addCleanup(self.guard.stop)
 def test_500_NY_unresponsive_is_SNR_and_parser_incomplete_stays_distinct(self):
  for org in ROSTER:
   record={'state':'NY','organization_name':org['name'],'ein':org['ein']}
   with patch.object(m,'trial_identity',return_value={'origin':'local'}),patch.object(m,'response_data_for_lookup',side_effect=lambda r,*a:dict(vars(r))):
    for code in ['NY_CONNECTOR_SOURCE_UNRESPONSIVE','NY_CONNECTOR_VERIFICATION_NETWORK_ERROR','NY_CONNECTOR_SEARCH_NETWORK_ERROR']:
     r=m.ny_connector_failure(record,code);self.assertEqual(r['status'],'Site Not Reachable');self.assertEqual(r['reason_code'],'NY_SOURCE_UNRESPONSIVE');self.assertTrue(r['source_availability']['terminal'])
    r=m.ny_connector_failure(record,'NY_CONNECTOR_INCOMPLETE');self.assertEqual(r['status'],'Unable to Confirm');self.assertNotIn('source_availability',r)
   with patch.object(m,'trial_identity',return_value=None),patch.object(m,'response_data_for_lookup',side_effect=lambda r,*a:dict(vars(r))):
    r=m.ny_connector_failure(record,'NY_CONNECTOR_SOURCE_UNRESPONSIVE');self.assertEqual(r['status'],'Unable to Confirm')
 def test_500_DC_timeout_source_failure_is_not_negative_and_queue_or_identity_mismatch_is_not_outage(self):
  from testing.test_dc_boss_discovery import scope
  for org in ROSTER:
   s=scope(org['name'],org['ein'])
   for reason in ['source_response_timeout','source_lookup_deadline','source_rendered_rows_changed','source_rail_wait_deadline','source_http_503']:
    r=dc.unavailable(s,{'ok':False,'reason':reason,'request':dc.request(s,'discover',terms=s['terms'])})
    self.assertFalse(r['success']);self.assertNotEqual(r['status'],'Not Registered')
    if reason in {'source_response_timeout','source_lookup_deadline'}:
     self.assertEqual(r['status'],'Site Not Reachable');self.assertEqual(r['reason_code'],'DC_BOSS_SOURCE_UNRESPONSIVE');self.assertTrue(r['source_availability']['terminal'])
    elif reason=='source_http_503':self.assertEqual(r['status'],'Site Not Reachable')
    else:self.assertEqual(r['status'],'Unable to Confirm')
 def test_500_OK_NC_implicit_rejection_is_signed_metadata_only_and_other_states_unchanged(self):
  with patch.object(m,'identity_review_pack',return_value='local-token'):
   for org in ROSTER:
    for state in ['OK','NC','NV','GA','AL','CT','MS','NY','DC']:
     record={'base':{'state':state},'expires':time.time()+100,'search_complete':True,'exclusive':True,'decisions':{'b':{'decision':'reject','implicit':True}},'records':[
      {'id':'a','name':org['name'],'identifier':'111','reviewable':True},{'id':'b','name':org['name']+' Other','identifier':'222','reviewable':True}]}
     r=m.identity_review_view(record);self.assertEqual(r['candidates'][1]['decision'],'reject')
     self.assertEqual(r['candidates'][1].get('implicit_decision',False),state in {'OK','NC'})
     record['decisions']['b'].pop('implicit');self.assertNotIn('implicit_decision',m.identity_review_view(record)['candidates'][1])
 def model(self,org):
  now=time.time();name=org['name'];parent=name+' Group'
  s={'kind':'ok-first-pass-v1','id':'00112233-4455-6677-8899-aabbccddeeff','owner':['qa@example.invalid','local'],
   'ein':org['ein'],'name':name,'registry_name':parent,'alternate_names':[parent],'terms':[name,parent],'issued':now-1,'expires':now+600,'first_page_limit':3}
  detail={'identifier':'222','name':parent,'url':ok.ok_verified_filing.DETAIL_URL+'222','status':'Active','rows':[]}
  receipt={'term':name,'phase':'rows','paged':False,'assisted':False,'rows':[{'id':'111','name':name},{'id':'222','name':parent}]}
  return s,{'phase':'detail','detail':detail,'receipts':[receipt],'inspect_candidates':True}
 def test_500_OK_selected_detail_and_rival_read_all_originals_before_review_no_automatic_identity_acceptance(self):
  for org in ROSTER:
   s,out=self.model(org)
   with ExitStack() as stack:
    for obj,name,value in [(m,'registry_name_is_safe_for_org',True),(ok,'confirms_competing_name',False),(ok,'distinct_registry_names',False),(ok,'matching_filing_office',False)]:stack.enter_context(patch.object(obj,name,return_value=value))
    stack.enter_context(patch.object(ok.ok_verified_filing,'filing_tax_id',return_value=(None,'')))
    plan=ok.finish(m,s,out);self.assertEqual(plan['phase'],'inspect-filings');self.assertEqual({f['id'] for f in plan['filings']},{'111','222'})
    originals=[{**out['detail'],'identifier':f['id'],'name':f['name'],'url':ok.ok_verified_filing.DETAIL_URL+f['id']} for f in plan['filings']]
    with self.assertRaises(ok.FilingIdentityReview) as caught:ok.finish(m,s,{**out,'candidate_details':originals})
    self.assertEqual({x[0] for x in caught.exception.candidates},{'111','222'});self.assertTrue(all(x[2] for x in caught.exception.candidates))
    for field,value in [('identifier','999'),('url','https://example.invalid/unrelated'),('name','Unrelated Organization')]:
     bad=copy.deepcopy(originals);bad[0][field]=value
     with self.assertRaises(ValueError):ok.finish(m,s,{**out,'candidate_details':bad})
 def test_500_OK_identity_image_retained_without_claiming_unverified_filing_status(self):
  with tempfile.TemporaryDirectory(prefix='cc-dec17-originals-') as tmp:
   store=ss.SQLiteStore(str(Path(tmp)/'images.sqlite'))
   for org in ROSTER:
    s,out=self.model(org);name=org['name'];identifier='111'
    image=Image.new('RGB',(640,360),'white');draw=ImageDraw.Draw(image);draw.text((15,15),name,fill='black');draw.text((15,45),'Fixture filing 111; status requires certificate review',fill='black');raw=io.BytesIO();image.save(raw,'JPEG')
    detail={'identifier':identifier,'name':name,'url':ok.ok_verified_filing.DETAIL_URL+identifier,'status':'In Existence','image':base64.b64encode(raw.getvalue()).decode(),'rows':[]}
    review=ok.FilingIdentityReview('Unconfirmed identity');review.candidates=[(identifier,name,detail)]
    def attach(row,context):row['identity_review']=context
    master=types.SimpleNamespace(attach_identity_review=attach)
    with patch.object(ok,'attach_receipts',side_effect=lambda s,receipts,row,**kwargs:row),patch.object(ok.ok_verified_filing,'recover',side_effect=ValueError('Certificate period unavailable')):
     r=ok.review_choices(master,s,out,review,store=store)
    record=r['identity_review']['records'][0];self.assertEqual(record['status'],'Unable to Confirm');self.assertEqual(r['status'],'Unable to Confirm');self.assertRegex(record['evidence_url'],r'^/state-snapshots/[a-f0-9]{64}\.pdf$')
    for field,value in [('identifier','999'),('url','https://example.invalid/foreign'),('name','Unrelated Organization')]:
     bad={**detail,field:value};review.candidates=[(identifier,name,bad)]
     with patch.object(ok,'attach_receipts',side_effect=lambda s,receipts,row,**kwargs:row),patch.object(ok.ok_verified_filing,'recover',side_effect=ValueError('Unconfirmed')):
      r=ok.review_choices(master,s,out,review,store=store)
     self.assertFalse(r['identity_review']['records'][0].get('evidence_url'))
 def test_exact_master_scope(self):
  prior=(Path(os.environ['CC_REPAIR_BASELINE'])/'registry_snapshot_server.py').read_text(encoding='utf-8');now=(ROOT/'registry_snapshot_server.py').read_text(encoding='utf-8')
  funcs=lambda s:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(s).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
  a,b=funcs(prior),funcs(now);self.assertEqual(set(a),set(b));self.assertEqual({k for k in a if a[k]!=b[k]},{'ny_connector_failure','identity_review_view','final_four_connector_request'})

if __name__=='__main__':
 assert len(ROSTER)==500 and len({o['ein'] for o in ROSTER})==500
 unittest.main()
