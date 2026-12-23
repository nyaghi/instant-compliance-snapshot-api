"""Native broad/exact evidence; modeled empty searches are separate controls."""
import ast,copy,json,subprocess,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m

ROOT=Path(__file__).resolve().parents[1]
CASES=json.loads((ROOT/'testing/fixtures/nv-native-large-first-page-20261223.json').read_bytes())['cases']

class LargeSeedAndOrder(unittest.TestCase):
 def test_three_original_exact_packets_retain_all_rows_and_large_seed_metadata(self):
  old=ast.parse(subprocess.check_output(['git','show','99a61b1:registry_snapshot_server.py'],cwd=ROOT).decode('utf8'))
  node=next(n for n in old.body if getattr(n,'name','')=='final_four_clean_evidence');env=dict(m.__dict__)
  exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-source-validator.py','exec'),env)
  for c in CASES:
   q=dict(state='NV',operation='search',name=c['query'],exact_above=20)
   rows=[dict(name=r['entityName'],identifier=r['nvBusinessId'],entity_type=r['entityType'],raw_status=r['status']) for r in c['exact']['items']]
   p=dict(state='NV',query=q,complete=True,verification_pending=False,rows=rows,total=len(rows),search_mode='EXACT_MATCH',broad_total=c['broad']['totalItemCount'])
   with self.assertRaisesRegex(ValueError,'field bound'):env['final_four_clean_evidence'](p,q)
   cleaned=m.final_four_clean_evidence(p,q);self.assertEqual([r['identifier'] for r in cleaned['rows']],[r['identifier'] for r in rows])
   for broad in [True,20,-1,'129038',2147483648]:
    with self.assertRaises(ValueError):m.final_four_clean_evidence({**p,'broad_total':broad},q)
   with self.assertRaises(ValueError):m.final_four_clean_evidence({**p,'total':10001},q)
   with self.assertRaises(ValueError):m.final_four_clean_evidence(p,{k:v for k,v in q.items() if k!='exact_above'})

 def test_observed_master_plan_keeps_every_reviewed_identity_and_defers_acronyms(self):
  primary='Example Research Foundation';ein='123456789';calls=[]
  aliases=['ERF','Example Research Organization']
  context=m.REVIEWED_NAME_CONTEXT.set({ein:aliases})
  try:
   def source(q):
    calls.append(q['name']);return dict(state='NV',query=q,complete=True,verification_pending=False,rows=[],total=0,search_mode='STARTS_WITH',broad_total=None)
   with patch.object(m,'trial_identity',return_value={'permanent_staging':True}):
    result=m.final_four_browser_lookup(m.checker.Organization(primary,ein),'NV',source,time.monotonic()+30)
   self.assertEqual(result.status,'Not Registered');self.assertEqual(calls[0],primary)
   self.assertEqual(calls[-1],'ERF');self.assertIn('example research',[name.casefold() for name in calls])
  finally:m.REVIEWED_NAME_CONTEXT.reset(context)

 def test_entered_short_legal_brands_stay_first_and_query_set_is_unchanged(self):
  for primary in ['CARE','ZEARN','N.A.A.C.P.']:
   required=[primary,'EX','Example Descriptive Name'];generated=['Example','ex']
   result=m.nv_acronyms_last(required,generated)
   self.assertEqual(result[0],primary);self.assertCountEqual(result,required+generated)
   self.assertLess(result.index('Example'),result.index('EX'));self.assertLess(result.index('Example'),result.index('ex'))

if __name__=='__main__':unittest.main()
