"""Original opaque-key records and their distinct displayed entity numbers."""
import copy,hashlib,json,unittest
from pathlib import Path
from unittest.mock import patch
from deployment import ca_record_identity as ids, source_visual_adapters as visual, state_snapshots as ss
import registry_snapshot_server as master

ROOT=Path(__file__).parent/'fixtures/ca-opaque-keys-20261223'
CASES=json.loads((ROOT/'source.json').read_bytes())['cases']

class OpaqueKeys(unittest.TestCase):
 def test_original_records_keep_their_selected_source_route_and_public_number(self):
  for case in CASES:
   with self.subTest(ein=case['ein']):
    entity=json.loads((ROOT/case['entity_file']).read_bytes())[0]
    records=json.loads((ROOT/case['registrations_file']).read_bytes())
    self.assertEqual(hashlib.sha256((ROOT/case['entity_file']).read_bytes()).hexdigest(),case['provenance'][0]['sha256'])
    name=entity['entityName'];org=master.checker.Organization(name,case['ein'])
    with patch.object(master.checker,'ca_evoke_entity_search_by_ein',return_value=[entity]),patch.object(master.checker,'ca_evoke_registrations_for_entity',return_value=records):
     result=master.checker.search_ca(None,org)
    self.assertTrue(result.success)
    run=ss.CaptureRun(name,case['ein'],'CA');visual.remember_ca_selected(run,result)
    hint=run.source_detail_hints[result.matched_registry_identifier]
    record=next(r for r in records if r.get('registrationNumber')==result.matched_registry_identifier)
    self.assertEqual(hint['url'],'https://ca-rcf.evokeplatform.com/app/publicPortal/registrationDetails/'+record['id'])
    self.assertEqual(hint['ca_registration_identity'][0],entity['entityId'])
    self.assertTrue(ids.registration_url(hint['url']))
    self.assertEqual(hint['registration_extract']['entity_id'],entity['id'])
    for change in [{'id':'../'+record['id']},{'entityRelated':{**record['entityRelated'],'id':'wrong-object'}},{'entityRelated':{**record['entityRelated'],'name':'Different entity - '+entity['entityId']}}]:
     self.assertIsNone(ids.registration_identity(record|change,entity,name))
 def test_nonnumeric_keys_cannot_be_inferred_from_a_similar_label(self):
  case=CASES[0];e=json.loads((ROOT/case['entity_file']).read_bytes())[0];r=json.loads((ROOT/case['registrations_file']).read_bytes())[0]
  self.assertIsNone(ids.registration_identity(r,None,e['entityName']))
  self.assertIsNone(ids.registration_identity(r,e|{'entityId':'123'},e['entityName']))
  for bad in ['','a','../object','a'*20,'a'*22,'https://elsewhere.test/id','a'*20+'.']:
   self.assertFalse(ids.internal_id(bad))
  for bad in ['https://elsewhere.test/app/publicPortal/registrationDetails/'+r['id'], 'https://ca-rcf.evokeplatform.com/app/publicPortal/registrationDetails/'+r['id']+'?other=1']:
   self.assertFalse(ids.registration_url(bad))

if __name__=='__main__':unittest.main()
