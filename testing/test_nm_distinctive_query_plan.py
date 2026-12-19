"""NM word-union transport controls; offline, no live registry requests."""
import json,os,re,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c

class QueryPlan(unittest.TestCase):
 def test_reported_names_retain_security_and_independent_initialism(self):
  required=['Center for a New American Security, Inc.','CENTER FOR A NEW AMERICAN SECURITY, INC.','Center For New American Security Inc','CNAS']
  self.assertEqual(c.nm_browser_courtesy_names(required,[]),['Security','CNAS'])
  self.assertEqual(c.nm_browser_courtesy_names(['National Kidney Foundation, Inc.','NKF'],[]),['Kidney','NKF'])
  self.assertEqual(c.nm_browser_courtesy_names(['National Foundation'],[]),['Foundation'])
  self.assertEqual(c.nm_browser_courtesy_names(['4-H'],[]),['H'])

 def test_500_distinct_plans_cover_every_reviewed_name_and_reject_wrong_eins(self):
  roster=json.loads(Path(os.environ['CC_INSTALLED_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len({c.canonical_ein_digits(r['ein']) for r in roster}),500)
  for org in roster:
   required=[org['name'],*org.get('aliases',[]),'Independent Reviewed Alternate']
   queries=c.nm_browser_courtesy_names(required,[])
   self.assertTrue(queries);self.assertTrue(all(len(q.split())==1 for q in queries))
   self.assertEqual(len(queries),len({q.casefold() for q in queries}))
   for name in required:
    literal=c.canonical_name_punctuation(name).replace("'",'').casefold()
    words=set(re.findall(r'[a-z0-9]+',literal))
    self.assertTrue(any(q.casefold() in words for q in queries),(name,queries))
   organization=c.checker.Organization(org['name'],org['ein']);seen=[]
   ein=c.canonical_ein_digits(org['ein']);wrong='999999999' if ein!='999999999' else '888888888'
   def source(q):
    seen.append(q)
    return dict(query=q,complete=True,rows=[dict(name=org['name'],ein=wrong)],total=1)
   with patch.object(c,'licensed_charity_names',return_value=(required,[])):
    result=c.nm_browser_lookup(organization,source)
   self.assertEqual(result.status,'Not Registered');self.assertTrue(result.success)
   self.assertEqual(seen[0],dict(state='NM',operation='search',ein=ein,name=''))
   self.assertEqual([q['name'] for q in seen[1:]],queries)
   def incomplete(q):
    return dict(query=q,complete=not bool(q['name']),rows=[],total=0)
   with patch.object(c,'licensed_charity_names',return_value=(required,[])):
    with self.assertRaises(ValueError):c.nm_browser_lookup(organization,incomplete)

if __name__=='__main__':unittest.main()
