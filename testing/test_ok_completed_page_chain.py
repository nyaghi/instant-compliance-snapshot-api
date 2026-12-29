"""Native consecutive-page coverage and adverse ordering controls."""
import copy,json,time,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import ok_first_pass as ok,state_snapshots as ss,search_history

class CompletedPages(unittest.TestCase):
 def setUp(self):
  self.case=json.loads((Path(__file__).parent/'fixtures/ok-consecutive-pages-20261229/case.json').read_bytes())
  pages=self.case['pages'];self.clock=pages[-1]['observed_at']+1
  self.scope=dict(kind='ok-first-pass-v1',id='actual-learning-forward-pages',ein=self.case['organization']['ein'],
   name=self.case['organization']['name'],terms=[self.case['query']],alternate_names=[],issued=pages[0]['observed_at']-1,
   expires=pages[0]['observed_at']+600,first_page_limit=3)
  self.receipt=dict(term=self.case['query'],phase='rows',paged=True,assisted=False,pagination_schema=1,
   pages=copy.deepcopy(pages),rows=[copy.deepcopy(r)for p in pages for r in p['rows']])
 def test_completed_original_sixteen_pages_support_a_negative_and_preserve_history(self):
  self.assertEqual(len(self.receipt['pages']),16);self.assertEqual(len(self.receipt['rows']),226)
  with tempfile.TemporaryDirectory()as tmp,patch.object(ok.time,'time',return_value=self.clock):
   store=ss.SQLiteStore(Path(tmp)/'source.db')
   result=ok.finish(m,self.scope,dict(phase='complete',receipts=[self.receipt]),store=store)
   self.assertTrue(result['success']);self.assertEqual(result['status'],'Not Registered')
   history=search_history.loaded(result['search_history_url'].split('/')[2],store)[1]
   self.assertFalse(history.get('incomplete_search'));self.assertEqual(history['queries'][0]['returned_rows'],226)
 def test_original_first_page_stays_inconclusive(self):
  receipt=dict(self.receipt,rows=self.receipt['pages'][0]['rows']);receipt.pop('pages');receipt.pop('pagination_schema')
  with patch.object(ok.time,'time',return_value=self.clock):
   result=ok.finish(m,self.scope,dict(phase='complete',receipts=[receipt]))
   self.assertEqual(result['status'],'Unable to Confirm');self.assertFalse(result['success'])
 def test_all_three_actual_complete_plans_keep_legitimate_duplicate_source_rows(self):
  plans=json.loads((Path(__file__).parent/'fixtures/ok-consecutive-pages-20261229/complete-plans.json').read_bytes())
  for plan in plans:
   # Actual page contents are unchanged; transport consumption clocks are
   # modeled separately from retained native capture timestamps/provenance.
   clock=1800000000;receipts=[]
   for term in plan['terms']:
    pages=copy.deepcopy(term['pages'])
    for page in pages:clock+=.01;page['observed_at']=clock
    rows=[r for page in pages for r in page['rows']]
    receipt=dict(term=term['term'],phase='rows',rows=rows,assisted=False,paged=len(pages)>1)
    if len(pages)>1:receipt.update(pagination_schema=1,pages=pages)
    receipts.append(receipt)
   scope=dict(self.scope,ein=plan['ein'],name=plan['name'],terms=[r['term']for r in receipts],issued=1800000000,expires=1800000600)
   with self.subTest(ein=plan['ein']),tempfile.TemporaryDirectory()as tmp,patch.object(ok.time,'time',return_value=clock+1):
    store=ss.SQLiteStore(Path(tmp)/'source.db');result=ok.finish(m,scope,dict(phase='complete',receipts=receipts),store=store)
    self.assertTrue(result['success']);self.assertEqual(result['status'],'Not Registered')
    history=search_history.loaded(result['search_history_url'].split('/')[2],store)[1]
    self.assertEqual(len(history['queries']),3);self.assertFalse(history.get('incomplete_search'))
 def test_skipped_repeated_reordered_changed_or_unfinished_pages_cannot_prove_negative(self):
  for mode in ['skip','repeat','reorder','changed','unfinished']:
   receipt=copy.deepcopy(self.receipt)
   if mode=='skip':receipt['pages'].pop(1)
   elif mode=='repeat':receipt['pages'][1]=copy.deepcopy(receipt['pages'][0])
   elif mode=='reorder':receipt['pages'][1],receipt['pages'][2]=receipt['pages'][2],receipt['pages'][1]
   elif mode=='changed':receipt['pages'][2]['rows'][0]['id']='999999999'
   else:
    receipt['pages']=receipt['pages'][:-1];receipt['rows']=[r for p in receipt['pages']for r in p['rows']]
   with self.subTest(mode=mode),patch.object(ok.time,'time',return_value=self.clock):
    if mode=='unfinished':
     result=ok.finish(m,self.scope,dict(phase='complete',receipts=[receipt]));self.assertFalse(result['success'])
    else:
     with self.assertRaises(ValueError):ok.finish(m,self.scope,dict(phase='complete',receipts=[receipt]))

if __name__=='__main__':unittest.main()
