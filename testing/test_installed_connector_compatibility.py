"""The installed staging connector must pass admission and signed continuation checks."""
import json, os, time, unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c

VERSION=json.loads(Path('deployment/staging_connector/manifest.json').read_text(encoding='utf-8'))['version']
FUTURE='0.6.'+str(int(VERSION.rsplit('.',1)[1])+1)
SUPPORTED_LEGACY={'0.6.135','0.6.136','0.6.137','0.6.138','0.6.139','0.6.140','0.6.141','0.6.142','0.6.143'}
# The one-release154 transition belonged to155. Later releases retain the
# recorded rejection and must accept their own installed version instead.
SUPPORTED=SUPPORTED_LEGACY|{VERSION}|({'0.6.154'} if VERSION=='0.6.155' else set())

class InstalledConnector(unittest.TestCase):
 def test_recorded_ywca_154_rejection_and_automatic_recovery(self):
  evidence=json.loads((Path(__file__).parent/'fixtures/connector154-admission-20261225.json').read_text(encoding='utf-8'))
  self.assertEqual(evidence['registry_source_coverage_count'],0)
  self.assertEqual(len(evidence['failures']),6)
  self.assertEqual({x['state'] for x in evidence['failures']},{'NY','IL','GA'})
  for failure in evidence['failures']:
   self.assertEqual(failure['http'],400)
   self.assertEqual(failure['connectorVersion'],'0.6.154')
   self.admission(failure['state'],evidence['organization_name'],evidence['ein'],'0.6.154')
   self.admission(failure['state'],evidence['organization_name'],evidence['ein'],VERSION)

 def test_recorded_three_state_rejection_for_the_shipped_connector(self):
  evidence=json.loads((Path(__file__).parent/'fixtures/connector145-admission-20261220.json').read_text(encoding='utf-8'))
  self.assertEqual(evidence['prior_http_status'],400)
  self.assertEqual(evidence['registry_source_coverage_count'],0)
  for state in evidence['states']:
   with self.subTest(state=state):
    self.admission(state,evidence['organization_name'],evidence['ein'],VERSION)

 def admission(self,state,name,ein,version=VERSION,trial=True,authorized=True):
  origin=c.NY_CONNECTOR_ORIGIN
  payload=dict(action='start',state=state,organization_name=name,ein=ein,
   connector_version=version,email='local@compliance-express.com',admin_passcode='fixture',device_id='local-device')
  def advance(record):
   self.assertEqual(record['connector_version'],version)
   record['pending']={'query_id':'local-query','query':{'ein':c.canonical_ein_digits(ein)}}
   return {'phase':'search',**record['pending']}
  with patch.object(c,'trial_identity',return_value={'origin':origin} if trial else None),patch.object(c,'is_verified_internal_passcode',return_value=authorized),patch.object(c,'NY_CONNECTOR_SIGNING_KEY','local-only-key-'*5),patch.object(c,'ny_connector_advance',side_effect=advance) as called:
   code,result=c.ny_connector_request(payload,origin)
   if trial and authorized and version in SUPPORTED:
    self.assertEqual(code,200,result);self.assertEqual(result['phase'],'search')
    record=c.ny_connector_unpack(result['check_token'],payload['email'],payload['device_id'])
    self.assertEqual(record['connector_version'],version)
    self.assertEqual(c.canonical_ein_digits(record['ein']),c.canonical_ein_digits(ein))
    self.assertEqual(record['organization_name'],name);self.assertEqual(record['state'],state)
    code,reply=c.ny_connector_request(payload|dict(action='cancel',check_token=result['check_token']),origin)
    self.assertEqual((code,reply['phase']),(200,'canceled'))
   else:
    self.assertEqual(code,403 if not authorized else 400,result);called.assert_not_called()

 def test_installed_and_previous_connector_preserve_admission_and_identity(self):
  for state in ['NY','IL','GA']:
   for version in ['0.6.135','0.6.136','0.6.137','0.6.138','0.6.139','0.6.140','0.6.141','0.6.142','0.6.143',VERSION]:
    with self.subTest(state=state,version=version):self.admission(state,'Start Small. Think Big.','27-1821066',version)

 def test_future_malformed_nontrial_and_unauthorized_remain_rejected(self):
  for state in ['NY','IL','GA']:
   for version in [FUTURE,'0.6.999',None,136]:
    with self.subTest(state=state,version=version):self.admission(state,'Public Charity Example','12-3456789',version)
   self.admission(state,'Public Charity Example','12-3456789',trial=False)
   self.admission(state,'Public Charity Example','12-3456789',authorized=False)

 def al_recovery(self,name,ein,version=VERSION):
  record=dict(state='AL',mode='standard',purpose='registration',recovery_protocol='al-unread-image-v1',
   connector_version=version,organization_name=name,ein=ein,issued=100,expires=1000,
   completed=[],al_verification_attempts=0,pending=dict(query_id='original-query',query=dict(state='AL',operation='search')))
  with patch.object(c,'trial_identity',return_value={'origin':'local'}):reply=c.al_uncertain_image_recovery(record,110)
  if version in SUPPORTED:
   self.assertIsNotNone(reply);self.assertEqual(reply['phase'],'search')
   self.assertNotEqual(reply['query_id'],'original-query');self.assertNotIn('verification',reply['query'])
   self.assertEqual(record['expires'],1000);self.assertEqual(record['ein'],ein)
   self.assertEqual(record['al_verification_attempts'],0)
   with patch.object(c,'trial_identity',return_value={'origin':'local'}):self.assertIsNone(c.al_uncertain_image_recovery(record,111))
  else:self.assertIsNone(reply)

 def test_al_preserves_existing_recovery_and_unknown_version_guards(self):
  for version in ['0.6.135',VERSION,FUTURE,None]:self.al_recovery('Public Charity Example','123456789',version)

 def test_il_recovery_retains_one_attempt_query_binding_and_deadline(self):
  for version in ['0.6.135',VERSION,FUTURE]:
   for wrong_query in [False,True]:
    record=dict(state='IL',purpose='registration',recovery_protocol='il-fresh-page-v1',connector_version=version,
     issued=100,expires=1000,pending=dict(query_id='original',query=dict(ein='123456789')))
    payload=dict(reason='NY_CONNECTOR_IL_VERIFICATION_PENDING',query_id='other' if wrong_query else 'original')
    with patch.object(c,'trial_identity',return_value={'origin':'local'}):reply=c.il_verification_recovery(record,payload,110)
    if wrong_query or version==FUTURE:self.assertIsNone(reply)
    else:
     self.assertEqual(reply['recovery']['attempt'],1);self.assertEqual(record['expires'],1000)
     self.assertNotEqual(reply['query_id'],'original')
     with patch.object(c,'trial_identity',return_value={'origin':'local'}):self.assertIsNone(c.il_verification_recovery(record,payload,111))

 def test_ny_detail_capability_is_preserved_for_installed_version(self):
  class ReachedLookup(Exception):pass
  for version in ['0.6.135','0.6.136','0.6.137','0.6.138','0.6.139','0.6.140','0.6.141','0.6.142','0.6.143',VERSION]:
   record=dict(state='NY',purpose='registration',connector_version=version,organization_name='Public Charity Example',ein='123456789',completed=[])
   with patch.object(c,'trial_identity',return_value={'origin':'local'}),patch.object(c,'search_ny_direct',side_effect=ReachedLookup) as lookup:
    with self.assertRaises(ReachedLookup):c.ny_connector_advance(record)
    self.assertIsNotNone(lookup.call_args.kwargs['registry_detail_provider'])

 @unittest.skipUnless(os.getenv('CC_INSTALLED_ROSTER500'),'Recorded roster required')
 def test_500_distinct_per_affected_state(self):
  roster=json.loads(Path(os.environ['CC_INSTALLED_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len(roster),500);self.assertEqual(len({c.canonical_ein_digits(x['ein']) for x in roster}),500)
  for org in roster:
   for state in ['NY','IL','GA']:
    with self.subTest(state=state,ein=org['ein']):self.admission(state,org['name'],org['ein'])
   with self.subTest(state='AL',ein=org['ein']):self.al_recovery(org['name'],org['ein'])
  if os.getenv('CC_INSTALLED_PROOF'):
   Path(os.environ['CC_INSTALLED_PROOF']).write_text(json.dumps(dict(passed=True,states=['NY','IL','GA','AL'],distinct_organizations_per_state=500,controlled_admissions_and_recovery=True,live_searches=0,connector_version=VERSION,checked_at=time.time())),encoding='utf-8')

if __name__=='__main__':unittest.main()
