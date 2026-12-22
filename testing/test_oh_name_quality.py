"""Original Ohio fields: content quality, exact identity and complete negatives."""
import hashlib,json,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
F=Path(__file__).parent/'fixtures/oh-name-quality-20261222'
MANIFEST=json.loads((F/'MANIFEST.json').read_text())
def source(ein):
 p=next(c for c in MANIFEST['cases'] if c['ein']==ein);raw=(F/p['file']).read_bytes()
 assert hashlib.sha256(raw).hexdigest()==p['sha256'];return raw
def read(ein):
 with patch.object(m,'identity_fetch',return_value=source(ein)):return m.identity_oh_names(ein,time.monotonic()+5)
class OhioNameQuality(unittest.TestCase):
 def setUp(self):m.IDENTITY_SOURCE_CACHE.clear()
 def test_three_real_non_name_dba_fields_do_not_become_verified_names(self):
  expected={'812593815':['Young Voices'],'454474704':['Pitzer Family Education Foundation'],'231727133':['Resources For Human Development, Inc.']}
  for ein,names in expected.items():
   with self.subTest(ein=ein):
    r=read(ein);self.assertEqual([n['name'] for n in r['names']],names)
    self.assertTrue(r['complete']);self.assertTrue(r['excluded_non_name_fields'])
 def test_three_real_completed_empty_tables_are_complete(self):
  for ein in ['362166962','521951681','208095826']:
   with self.subTest(ein=ein):r=read(ein);self.assertEqual(r['names'],[]);self.assertTrue(r['complete'])
 def test_real_legal_director_names_and_real_dbas_remain(self):
  expected={'237136046':['American School Band Directors Association'],'310537177':['Board of Directors of Wittenberg College','Wittenberg University'],'410906322':['National Association of Collegiate Directors of Athletics','NACDA']}
  for ein,names in expected.items():
   with self.subTest(ein=ein):self.assertEqual([n['name'] for n in read(ein)['names']],names)
 def test_three_real_short_acronyms_remain(self):
  for ein,alias in [('131610451','USO'),('133871360','ACLU'),('953510055','CCF')]:
   with self.subTest(ein=ein):self.assertIn(alias,[n['name'] for n in read(ein)['names']])
 def test_known_bad_fields_do_not_turn_the_completed_source_into_a_failure(self):
  with patch.object(m,'identity_fetch',return_value=source('812593815')):
   r=m.identity_source_result('OH','812593815',time.monotonic()+5)
  self.assertTrue(r['complete']);self.assertEqual([n['name'] for n in r['names']],['Young Voices'])
 def test_mismatched_ein_cannot_become_a_completed_negative(self):
  with patch.object(m,'identity_fetch',return_value=source('812593815')):
   with self.assertRaises(ValueError):m.identity_oh_names('999999999',time.monotonic()+5)
 def test_controlled_role_variants_preserve_brands_and_user_edits(self):
  for value in ['Executive Director','Interim Executive Director','Chief Executive Officer','Chief Financial Officer']:
   self.assertEqual(m.identity_oh_non_name_dba(value),'role_title')
  for value in ['CEO','CFO','Executive Director Foundation','Directors Guild Foundation','Chief Petty Officer Scholarship Fund','Managing Directors Association']:
   self.assertEqual(m.identity_oh_non_name_dba(value),'')
  self.assertEqual(m.normalize_reviewed_names(['Executive Director']),['Executive Director'])
 def test_empty_marker_cannot_override_a_foreign_record(self):
  raw=source('362166962').decode();raw=raw.replace('No organizations found','No organizations found</td></tr><tr><td>Other Charity</td><td></td><td>99-9999999</td></tr><tr><td>')
  with patch.object(m,'identity_fetch',return_value=raw.encode()):r=m.identity_oh_names('362166962',time.monotonic()+5)
  self.assertFalse(r['complete']);self.assertEqual(r['names'],[])
 def test_empty_marker_cannot_override_a_malformed_record(self):
  raw=source('362166962').decode();raw=raw.replace('No organizations found','No organizations found</td></tr><tr><td>Partial Charity</td><td>Missing identity column</td></tr><tr><td>')
  with patch.object(m,'identity_fetch',return_value=raw.encode()):r=m.identity_oh_names('362166962',time.monotonic()+5)
  self.assertFalse(r['complete']);self.assertEqual(r['names'],[])
 def test_cache_invalidates_only_the_changed_ohio_source_contract(self):
  old=('812593815','OH','live-v2');m.IDENTITY_SOURCE_CACHE[old]=(time.time()+300,{'names':[{'name':'Executive Director'}],'complete':True})
  with patch.object(m,'identity_fetch',return_value=source('812593815')) as fetch:
   r=m.identity_source_result('OH','812593815',time.monotonic()+5)
  self.assertTrue(fetch.called);self.assertEqual([n['name'] for n in r['names']],['Young Voices'])
  self.assertEqual(m.identity_source_cache_key('PA','812593815'),('812593815','PA','live-v2'))
if __name__=='__main__':unittest.main(verbosity=2)
