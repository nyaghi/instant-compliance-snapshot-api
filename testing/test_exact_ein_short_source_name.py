"""Typed short names survive cleanup only with current exact-EIN source proof."""
import hashlib,json,os,re,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import state_snapshots as s
from testing.test_gates22_23_capture_budget import fixture_image

AK='https://online-registrations-law.alaska.gov/TLP/WebDoc/_/'
NJ='https://charportal.dca.njoag.gov/CHR-Public-Details-Page/?id=11111111-1111-1111-1111-111111111111&rid=22222222-2222-2222-2222-222222222222'

class ShortSourceName(unittest.TestCase):
 def case(self,state,name='NAF — National Academy Foundation',ein='133480246',short='NAF',wrong=''):
  ein=s.digits(ein);org=m.checker.Organization(name,ein)
  result=m.checker.StateResult(name,ein,state,'Delinquent' if state=='AK' else 'Current',AK if state=='AK' else NJ)
  result.success=True;result.matched_registry_name=name
  result.matched_registry_identifier='' if state=='AK' else ein
  result.raw_status_text='Registration Cycle: 2026' if state=='AK' else 'Compliant | Next Filing Due: 6/30/2027'
  run=s.CaptureRun(name,ein,state)
  source_ein='999999999' if wrong=='ein' else ein
  text=f'2026\n{source_ein}\n{short}\nRegistration Cycle: 2026\nCompliant\nNext Filing Due: 6/30/2027'
  raw=fixture_image(text);run.document(AK if state=='AK' else NJ,raw,'image',text)
  if state=='AK':
   run.ak_selected_cycle_images={hashlib.sha256(raw).hexdigest():dict(ein=source_ein,year=2025 if wrong=='cycle' else 2026,name=short,name_is_ein=False)}
   if wrong=='image':run.ak_selected_cycle_images={'0'*64:next(iter(run.ak_selected_cycle_images.values()))}
  else:
   body=(f'<html><input id="name" value="{short}"><input readonly id="crsm_federalein" value="{source_ein}">'
    '<input readonly id="accountnumber" value="CH3395400"><select readonly id="crsm_filestanding">'
    '<option selected>Compliant</option></select></html>')
   result._cc_nj_selected_fields=m.nj_selected_detail_fields(body)
   if wrong=='origin':result.source_url=NJ.replace('charportal.dca.njoag.gov','unrelated.example')
  if wrong=='state':result.state='CA'
  if wrong=='run':run.ein='999999999'
  return org,result,run,raw

 def pipeline(self,state,name,ein,short='NAF'):
  org,result,run,raw=self.case(state,name,ein,short)
  token=s.CURRENT.set(run)
  try:
   with patch.object(m,'known_names_for_ein',return_value=[]):
    m.fill_registry_match_from_text(result,'',org);m.normalize_registry_match_fields(result,org)
   self.assertEqual(result.matched_registry_name,short)
   self.assertEqual(result.verified_registry_ein,s.digits(ein))
   self.assertEqual(result.status,'Delinquent' if state=='AK' else 'Current')
   row=dict(state=state,organization_name=name,ein=s.digits(ein),success=True,status=result.status,
       matched_registry_name=result.matched_registry_name,matched_registry_identifier=result.matched_registry_identifier,
       verified_registry_ein=result.verified_registry_ein,raw_status_text=result.raw_status_text,source_url=result.source_url)
   finished=run.finish(row);self.assertEqual(len(finished.get('_worker_source_archives',[])),1)
   asset=finished['_worker_source_archives'][0]
   meta,original=s.validate_asset(asset,ein=s.digits(ein),state=state,run_id=run.run_id)
   self.assertEqual(original,raw);self.assertEqual(meta['record_name'],short)
   return finished
  finally:s.CURRENT.reset(token)

 def test_reported_source_name_survives_to_original_archive(self):
  for state in ['AK','NJ']:
   with self.subTest(state=state):self.pipeline(state,'NAF — National Academy Foundation','133480246')

 def test_wrong_ein_cycle_image_run_origin_state_do_not_restore(self):
  for state,controls in [('AK',['ein','cycle','image','run','state']),('NJ',['ein','origin','state'])]:
   for wrong in controls:
    with self.subTest(state=state,wrong=wrong):
     _,result,run,_=self.case(state,wrong=wrong);token=s.CURRENT.set(run)
     try:self.assertFalse(m.restore_exact_ein_short_source_name(result));self.assertEqual(result.matched_registry_name,'NAF — National Academy Foundation')
     finally:s.CURRENT.reset(token)

 def test_no_source_proof_or_noise_never_turns_short_alias_into_identity(self):
  for short in ['EIN','DBA','INC','LLC','123','A','Unrelated Long Name']:
   for state in ['AK','NJ']:
    _,result,run,_=self.case(state,short=short);token=s.CURRENT.set(run)
    try:self.assertFalse(m.restore_exact_ein_short_source_name(result))
    finally:s.CURRENT.reset(token)

 @unittest.skipUnless(os.getenv('CC_SHORT_SOURCE_ROSTER500'),'Recorded roster required')
 def test_500_distinct_per_affected_state(self):
  roster=json.loads(Path(os.environ['CC_SHORT_SOURCE_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len(roster),500);self.assertEqual(len({s.digits(x['ein']) for x in roster}),500)
  for state in ['AK','NJ']:
   for i,org in enumerate(roster):
    with self.subTest(state=state,ein=org['ein']):self.pipeline(state,org['name'],org['ein'],'X'+str(i).zfill(3))
  if os.getenv('CC_SHORT_SOURCE_PROOF'):
   Path(os.environ['CC_SHORT_SOURCE_PROOF']).write_text(json.dumps(dict(passed=True,distinct_organizations_per_state=500,states=['AK','NJ'],controlled_archive_cases=1000,live_searches=0)))

if __name__=='__main__':unittest.main()
