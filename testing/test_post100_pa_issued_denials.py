"""Six additional own-source issued denial variants; no synthetic cases counted."""
import hashlib,json,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as master
from testing.test_post100_source_contracts import prior_function
class IssuedDenials(unittest.TestCase):
 def test_independent_expired_and_blank_expiration_issued_denials(self):
  root=Path(__file__).parent/'fixtures/post100-pa-denial-20261225';receipts=json.loads((root/'issued-denial-receipts.json').read_bytes());self.assertEqual(len({r['ein']for r in receipts}),6);old=prior_function('registry_snapshot_server.py','pa_completed_name_rows',vars(master))
  for case in receipts:
   with self.subTest(ein=case['ein']),patch.object(master,'known_names_for_ein',return_value=[]):
    raw=(root/case['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),case['sha256']);d=json.loads(raw);self.assertEqual(d['Table1'],[{'RESULTCOUNT':len(d['Table'])}]);org=master.checker.Organization(case['name'],case['ein']);self.assertEqual(old(org,d['Table'],case['source_url']).status,'Exempt');result=master.pa_completed_name_rows(org,d['Table'],case['source_url']);self.assertEqual(result.status,'Delinquent');self.assertTrue(result.success);self.assertEqual(result.matched_registry_identifier,case['source_certificate']);self.assertEqual(result.raw_status_text,'Exemption Denied'+(' | Expiration Date: '+case['source_expiration'][:10]if case['source_expiration']else''))
