"""Offline CA discovery controls for a serialized missing DBA; no live requests."""
import json,os,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c

class NullDBA(unittest.TestCase):
 def test_reported_national_kidney_source_shape(self):
  rows=[dict(fein='13-1673104',entityName='NATIONAL KIDNEY FOUNDATION, INC.',legalName='NATIONAL KIDNEY FOUNDATION, INC.',dba='null')]
  with patch.object(c,'identity_discovery_fetch',return_value=json.dumps(rows).encode()) as fetch:
   result=c.identity_ca_names('131673104',time.monotonic()+5)
  fetch.assert_called_once()
  self.assertEqual([n['name'] for n in result['names']],['NATIONAL KIDNEY FOUNDATION, INC.']*2)
  self.assertEqual(result['organization_records'][0]['names'],['NATIONAL KIDNEY FOUNDATION, INC.']*2)
  self.assertTrue(result['complete'])

 def test_only_whole_discovered_alias_token_is_removed(self):
  for value in ['null',' NULL ','Null; null',';null;']:
   self.assertEqual(c.identity_dba_list(value),[])
  self.assertEqual(c.identity_dba_list('Null Foundation; Real Name, Inc.; null'),['Null Foundation','Real Name, Inc.'])
  self.assertEqual(c.identity_dba_list('The Null Project'),['The Null Project'])
  self.assertEqual(c.normalize_reviewed_names(['null']),['null'])
  self.assertEqual(c.identity_candidate('Null','CA','Legal name','https://source')['name'],'Null')

 def test_500_distinct_ca_discovery_preserves_names_identity_and_other_aliases(self):
  roster=json.loads(Path(os.environ['CC_INSTALLED_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len({c.canonical_ein_digits(r['ein']) for r in roster}),500)
  for org in roster:
   ein=c.canonical_ein_digits(org['ein']);alias=org['name']+' Public Program'
   wrong='999999999' if ein!='999999999' else '888888888'
   rows=[dict(fein=ein,entityName=org['name'],legalName=org['name'],dba='null; '+alias),dict(fein=wrong,entityName='Wrong Affiliate',dba='Wrong Alias')]
   with patch.object(c,'identity_discovery_fetch',return_value=json.dumps(rows).encode()):
    result=c.identity_ca_names(ein,time.monotonic()+5)
   self.assertEqual([n['name'] for n in result['names']],[org['name'],org['name'],alias])
   self.assertEqual(result['organization_records'][0]['names'],[org['name'],org['name'],alias])
   self.assertEqual(result['organization_records'][0]['ein'],ein)
   self.assertTrue(result['complete'])
   with patch.object(c,'identity_discovery_fetch',return_value=b'[]'):
    self.assertEqual(c.identity_ca_names(ein,time.monotonic()+5)['names'],[])

if __name__=='__main__':unittest.main()
