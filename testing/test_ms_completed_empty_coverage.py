"""Source-backed query-routing regression; not full organization qualification.

Reads only independently captured responses for the same selected organization.
Unknown requests stop acquisition; no absent response is supplied as a negative.
"""
import json,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import registry_snapshot_server as master

class MissingOriginalCapture(Exception):pass

class CompletedEmptyCoverage(unittest.TestCase):
 def test_empty_contains_does_not_repeat_containing_suffix_forms(self):
  root=Path(os.environ.get('CC_MS_SOURCE_ROOT',Path(__file__).parent/'fixtures/ms-empty-contains-20261222'))
  if (root/'cases.json').exists():cases=json.loads((root/'cases.json').read_text(encoding='utf-8'))
  else:
   plan=json.loads((root/'SOURCE-COLLECTION100.json').read_text(encoding='utf-8'))
   cases=[dict(plan['organizations'][index-1],index=index,proof=proof) for index,proof in [(28,'CNAS'),(63,'K Kellogg'),(94,'50BY40 INC')]]
  for case in cases:
   index,proof=case['index'],case['proof']
   with self.subTest(index=index):
    captures={}
    for path in (root/'native100'/case['case']).rglob('search-*.json'):
     data=json.loads(path.read_text(encoding='utf-8'));old=captures.get(data['query'])
     if old is None or data.get('observed_at','')>old.get('observed_at',''):captures[data['query']]=data
    seen=[];completed_empty=[]
    def evidence(query):
     self.assertEqual(query['operation'],'search')
     name=query['name'];seen.append(name)
     self.assertFalse(any(term.casefold() in name.casefold() for term in completed_empty),
                      'Redundant search after completed empty Contains: '+name)
     data=captures.get(name)
     if data is None:raise MissingOriginalCapture(name)
     self.assertEqual(data['query'],json.loads(data['request']['body'])['entityName'])
     self.assertEqual(data['response']['status'],200)
     self.assertEqual(data['rows'],[])
     if name==proof:completed_empty.append(name)
     return {'state':'MS','query':query,'complete':True,'verification_pending':False,'rows':[],'total':0}
    with patch.object(master,'trial_identity',return_value={'origin':'https://charityclarity-final-four-29-2.onrender.com'}):
     try:master.ms_browser_lookup(master.checker.Organization(case['name'],case['ein']),evidence,case['reviewed_aliases'])
     except MissingOriginalCapture:pass
    self.assertIn(proof,seen)

if __name__=='__main__':unittest.main()
