"""Three real AR optional-word contexts; mutations are supplemental only."""
import ast,hashlib,json,re,subprocess,unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import registry_snapshot_server as m
ROOT=Path(__file__).parent/'fixtures/ar-optional-word-20261225'

def prior():
 text=subprocess.check_output(['git','show','0baa929:registry_snapshot_server.py'],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='search_ar_precise');env=dict(vars(m));exec(compile(ast.Module(body=[node],type_ignores=[]),'deployed-ABS-search','exec'),env);return env

class AROptionalWord(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(headless=True,executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',proxy={'server':'http://127.0.0.1:9'})
 @classmethod
 def tearDownClass(cls):cls.browser.close();cls.pw.stop()
 def lookup(self,c,old=False,unconfirmed_coverage=False):
  sources={x['query']:x for x in c['queries']};context=self.browser.new_context();missing=[]
  def route(r):
   if r.request.resource_type!='document' or urlsplit(r.request.url).hostname!='sos-corp-search.ark.org':r.abort();return
   query=parse_qs(urlsplit(r.request.url).query).get('name',[''])[0]
   if not query:raw=(ROOT/'supporting-search-form.html').read_bytes()
   elif query not in sources:missing.append(query);r.abort();return
   else:
    s=sources[query];raw=(ROOT/s['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),s['sha256'])
   r.fulfill(status=200,content_type='text/html',headers={'Content-Security-Policy':"script-src 'none'; connect-src 'none'"},body=raw)
  context.route('**/*',route);page=context.new_page();observed=[];env=prior()if old else None
  real_plan=m.ar_reviewed_search_plan
  def recorded_plan(org,generated):
   # Replay the actually observed query slice, not an invented full plan.
   # Full acquisition/history/archiving runs are separately tested on103 cases.
   _,prefixes=real_plan(org,generated)
   approved=[org.organization_name,*c['aliases'],*m.equivalent_name_queries(org.organization_name,org.ein)]
   return list(dict.fromkeys([*sources,*approved])),prefixes
  with patch.object(m,'ar_reviewed_search_plan',side_effect=recorded_plan),patch.object(m,'known_names_for_ein',return_value=c['aliases']),patch.object(m,'initial_source_call',side_effect=lambda state,fn,*a,**kw:fn(*a,**kw)):
   if env:env.update(known_names_for_ein=m.known_names_for_ein,initial_source_call=m.initial_source_call,ar_reviewed_search_plan=m.ar_reviewed_search_plan)
   fn=env['search_ar_precise']if env else m.search_ar_precise
   if unconfirmed_coverage:
    # Synthetic missing-coverage guard, not another organization/source input.
    with patch.object(m,'reviewed_identity_queries_completed',return_value=False):result=fn(page,m.checker.Organization(c['name'],c['ein']),_query_observations=observed)
   else:result=fn(page,m.checker.Organization(c['name'],c['ein']),_query_observations=observed)
  context.close();self.assertFalse(missing,missing);return result,observed
 def test_three_recorded_query_slices_prior_and_candidate(self):
  cases=json.loads((ROOT/'receipts.json').read_bytes());self.assertEqual(len({c['ein']for c in cases}),3)
  for c in cases:
   with self.subTest(ein=c['ein']):
    before,old=self.lookup(c,True);after,new=self.lookup(c);old_queries=[x['query']for x in old];new_queries=[x['query']for x in new]
    if c['ein']=='391534049':
     self.assertFalse(before.success);self.assertEqual(before.status,'Unable to Verify');self.assertIn('Health',old_queries);self.assertEqual(after.status,m.checker.STATUS_NOT_REGISTERED);self.assertTrue(after.success);self.assertNotIn('Health',new_queries);self.assertIn('Vivent',new_queries);self.assertEqual(len(new_queries),4);self.assertTrue(all(o['result_read']=='empty'for o in new))
    elif c['ein']=='463169470':
     self.assertEqual(before.status,after.status);self.assertTrue(after.success);self.assertIn('Ventures',old_queries);self.assertNotIn('Ventures',new_queries);self.assertIn('Camelback',new_queries)
    else:
     self.assertEqual(before.status,after.status);self.assertIn('Coders',old_queries);self.assertIn('Coders',new_queries);self.assertTrue(any(x['query']=='Resilient'and x['result_read']=='rows'for x in new))
 def test_missing_required_identity_coverage_cannot_narrow_or_finalize(self):
  c=json.loads((ROOT/'receipts.json').read_bytes())[0];result,observed=self.lookup(c,unconfirmed_coverage=True);self.assertFalse(result.success);self.assertIn('Health',[o['query']for o in observed])
 def test_unrelated_alias_partial_stem_and_invalid_queries_are_not_covered(self):
  # Supplemental boundary inputs only; zero new independently evidenced cases.
  for query,empty,names in [('Health',[],['Vivent Health']),('Health',['Viven'],['Vivent Health']),('Health',['Vivent'],['Vivent Health','Other Health']),('Health',['Community'],['Community Health']),('Vivent Health',['Vivent'],['Vivent Health']),('Health',['Vivent%'],['Vivent Health'])]:self.assertEqual(m.ar_empty_stem_for_optional_word(query,empty,names),'')
 def test_master_diff_from_abs_is_only_optional_ar_retrieval(self):
  before=ast.parse(subprocess.check_output(['git','show','0baa929:registry_snapshot_server.py'],text=True,encoding='utf8'));after=ast.parse(Path('registry_snapshot_server.py').read_text(encoding='utf8'))
  for tree in [before,after]:tree.body=[n for n in tree.body if not isinstance(n,ast.FunctionDef)or n.name not in {'search_ar_precise','ar_empty_stem_for_optional_word'}]
  self.assertEqual(ast.dump(before),ast.dump(after))
if __name__=='__main__':unittest.main()
