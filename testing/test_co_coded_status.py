"""Real Colorado notice and historical-name response regressions."""
from pathlib import Path
import io,json,time,unittest
from unittest.mock import patch
import registry_snapshot_server as m

ROOT=Path(__file__).parent/'fixtures/co-coded-status-20261229'
CASES=json.loads((ROOT/'PROVENANCE.json').read_text())['cases']

class ColoradoCodedStatus(unittest.TestCase):
 def lookup(self,case,name=None,rows=None):
  body=(ROOT/(case['ein']+'.json')).read_bytes()if rows is None else json.dumps(rows).encode()
  def read(request,*args,**kwargs):
   self.assertEqual(request.full_url,case['source_url']);response=io.BytesIO(body);response.status=200;return response
  org=m.checker.Organization(name or case['name'],case['ein'])
  with patch.object(m.urllib.request,'urlopen',side_effect=read),patch.object(m,'trial_identity',return_value={'permanent_staging':True}),patch.object(m,'log_event',lambda *a,**k:None):
   result=m.co_api_fallback_result(org)
   return result,m.response_data_for_lookup(result,result.raw_status_text,org,org.organization_name,org.ein,'CO',time.perf_counter())

 def test_original_real_names_do_not_raise_and_code_remains_visible(self):
  for case in CASES:
   with self.subTest(ein=case['ein']):
    result,data=self.lookup(case)
    if case['expected_identity_hold']:
     self.assertEqual(data['status'],'Unable to Confirm');self.assertNotEqual(data['status'],'Not Registered');self.assertFalse(result.success)
    else:
     self.assertTrue(result.success);self.assertTrue(data['matched_registry_identifier'])
     if result.raw_status_text.startswith('Current Status: EXEMPT |'):
      self.assertEqual(data['status'],'Exempt')
     if data['status']=='Suspended'and 'Current Status:'in result.raw_status_text:
      code=result.raw_status_text.split('Current Status:',1)[1].split('|',1)[0].strip()
      self.assertIn(code,data['comments']);self.assertNotIn('does not include the specific state status',data['comments'])

 def test_original_historical_name_conflict_does_not_become_negative(self):
  for case in CASES:
   for entry in case['secondary_names']:
    with self.subTest(ein=case['ein'],name=entry['name']):
     result,data=self.lookup(case,entry['name']);self.assertEqual(data['status'],'Unable to Confirm');self.assertFalse(result.success)

 def test_empty_completed_response_and_wrong_ein_are_distinct(self):
  case=CASES[0];_,empty=self.lookup(case,rows=[]);self.assertEqual(empty['status'],'Not Registered')
  foreign=next(x for x in CASES if x['ein']!=case['ein']);rows=json.loads((ROOT/(foreign['ein']+'.json')).read_bytes());result,data=self.lookup(case,rows=rows)
  self.assertEqual(data['status'],'Unable to Confirm');self.assertFalse(result.success)

if __name__=='__main__':unittest.main()
