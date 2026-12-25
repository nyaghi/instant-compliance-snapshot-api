"""Source-backed initial HTTP202 contract, with explicit supplemental UI doubles."""
import ast,hashlib,json,subprocess,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
import registry_snapshot_server as master
from deployment.source_availability import apply
ROOT=Path(__file__).parent/'fixtures/ar-form-readiness-20261225'

class ARFormReadiness(unittest.TestCase):
 def test_three_independent_actual_unavailable_form_results(self):
  receipts=json.loads((ROOT/'prior-no-form-receipts.json').read_bytes());self.assertEqual(len({r['ein']for r in receipts}),3)
  for receipt in receipts:
   raw=(ROOT/receipt['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),receipt['fixture_sha256']);result=json.loads(raw)
   if 'row_index'in receipt:result=result[receipt['row_index']]
   self.assertEqual(result['ein'].replace('-',''),receipt['ein']);self.assertEqual(result['error'],'AR bounded lookup did not expose usable rows');self.assertEqual(result['status'],'Site Not Reachable');self.assertFalse(result.get('source_availability'));self.assertFalse(result.get('identity_review'));self.assertFalse(result.get('matched_registry_name'))

 def test_three_independent_original_initial202_source_contexts(self):
  receipts=json.loads((ROOT/'receipts.json').read_bytes())[:3]
  self.assertEqual(len({r['ein']for r in receipts}),3)
  for r in receipts:
   raw=(ROOT/r['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),r['fixture_sha256']);data=json.loads(raw)
   self.assertTrue(any(e.get('http_status')==202 for e in data['network_events']))

 def test_script_only_cloudfront_reference_waits_for_usable_form(self):
  # Synthetic readiness transition only: no fabricated registry records or orgs.
  page=MagicMock();page.locator.return_value.count.side_effect=[0,1]
  text=subprocess.check_output(['git','show','86e5039:registry_snapshot_server.py'],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='ar_wait_for_search_form');env=dict(vars(master));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-form-wait','exec'),env)
  body='Loading\n<html><script src="https://cloudfront.example/challenge.js"></script></html>'
  with patch.object(master,'registry_page_body',return_value=body):
   env['registry_page_body']=master.registry_page_body
   self.assertFalse(env['ar_wait_for_search_form'](page,1000))
   page.locator.return_value.count.side_effect=[0,1]
   self.assertTrue(master.ar_wait_for_search_form(page,1000))
  page.wait_for_timeout.assert_called_once_with(500)

 def test_unavailable_form_has_typed_source_failure_and_no_name_fanout(self):
  # Boundary control grounded in the recorded Hall live no-form failure;
  # the unavailable DOM itself was not retained and is not reconstructed.
  raw=json.loads((ROOT/'hall-live-first-recovery.json').read_bytes())[0]
  page=MagicMock();org=master.checker.Organization(raw['organization_name'],raw['ein'])
  with patch.object(master,'known_names_for_ein',return_value=[]),patch.object(master,'ar_wait_for_search_form',return_value=False),patch.object(master,'registry_page_body',return_value=''),patch.object(master,'initial_source_call',side_effect=lambda state,fn,*a,**kw:fn(*a,**kw)):
   result=master.search_ar_precise(page,org)
  self.assertEqual(result.status,'Site Not Reachable');self.assertEqual(result.status_reason,'AR_INITIAL_SOURCE_UNREACHABLE');self.assertFalse(result.success)
  self.assertEqual(page.goto.call_count,1);page.get_by_role.return_value.click.assert_not_called();self.assertEqual(result.queries_completed,[])
  classified=apply(vars(result).copy());self.assertEqual(classified['source_availability']['signal'],'AR_INITIAL_SOURCE_UNREACHABLE')

if __name__=='__main__':unittest.main()
