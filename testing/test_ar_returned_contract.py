"""Independent original AR pagination and reviewed-name regressions.

Source rows, DOM and native bytes are unchanged. Mutated identity guards are
supplemental controls and are never counted as organizations.
"""
import ast,copy,hashlib,json,subprocess,sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import registry_snapshot_server as master
from deployment import ar_returned_rows as source,validated_search_history as history
ROOT=Path(__file__).parent/'fixtures/ar-returned-contract-20261225'
def prior(path,name,scope):
 text=subprocess.check_output(['git','show','4eeca24:'+path],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name==name);env=dict(scope);exec(compile(ast.Module(body=[node],type_ignores=[]),'actual-prior-build','exec'),env);return env[name]
class ARReturnedContract(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(headless=True,executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe')
 @classmethod
 def tearDownClass(cls):cls.browser.close();cls.pw.stop()
 def test_three_real_paginated_source_conditions_reconcile_complete_rows_or_withhold(self):
  cases=json.loads((ROOT/'pagination-receipts.json').read_bytes());self.assertEqual(len({c['ein']for c in cases}),3);old_read=prior('registry_snapshot_server.py','ar_result_rows',vars(master));old_finish=prior('deployment/validated_search_history.py','finish_ar',vars(history))
  for c in cases:
   with self.subTest(ein=c['ein']):
    raw=(ROOT/c['source_file']).read_bytes();dom=(ROOT/c['dom_file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),c['source_sha256']);self.assertEqual(hashlib.sha256(dom).hexdigest(),c['dom_sha256']);self.assertEqual(hashlib.sha256((ROOT/c['png_file']).read_bytes()).hexdigest(),c['png_sha256']);total=len(BeautifulSoup(raw,'html.parser').select('table tbody tr'));self.assertGreater(total,50)
    context=self.browser.new_context();context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',headers={'Content-Security-Policy':"default-src 'none'"},body=dom)if route.request.url==c['url']else route.abort());page=context.new_page();page.goto(c['url']);org=master.checker.Organization(c['name'],c['ein']);active=SimpleNamespace(name=c['query'],run=SimpleNamespace(state='AR'),rows=[],rows_valid=True,bad_read=False,complete=MagicMock());body=master.registry_page_body(page)
    with patch.object(history,'_ar',return_value=active):
     before=old_read(page,org);self.assertEqual(len(before),50);old_finish(active,body,c['url'],False);self.assertEqual(len(active.complete.call_args.args[0]),50);active.complete.reset_mock();probe=source.Probe(page,c['query']);probe.accept(c['url'],200,raw)
     try:after=master.ar_result_rows(page,org,probe)
     finally:probe.close()
     history.finish_ar(active,body,c['url'],False)
     if total<100:
      self.assertEqual(len(after),total);self.assertTrue(source.complete(after,c['url'],c['query']));self.assertEqual(len(active.complete.call_args.args[0]),total);self.assertTrue(master.ar_complete_literal_result(c['query'],body,after));altered=copy.deepcopy(after);altered[0]['status']='changed';self.assertFalse(source.complete(altered))
     else:
      self.assertFalse(source.complete(after));self.assertTrue(active.bad_read);active.complete.assert_not_called()
     # A response for another query or a contradictory DOM count is no proof.
     probe=source.Probe(page,c['query']);probe.accept(c['url']+'-other',200,raw);self.assertIsNone(probe.read(org,master));probe.close()
    context.close()
 def test_actual_reviewed_alias_rejected_by_primary_scope_stays_for_signed_confirmation(self):
  c=json.loads((ROOT/'alias-receipt.json').read_bytes());raw=(ROOT/'villanova.html').read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),c['dom_sha256']);self.assertEqual(hashlib.sha256((ROOT/'villanova.png').read_bytes()).hexdigest(),c['png_sha256']);cells=BeautifulSoup(raw,'html.parser').select_one('table tbody tr').find_all('td');row=dict(zip(source.FIELDS,[x.get_text(' ',strip=True)for x in cells]));org=master.checker.Organization(c['name'],c['ein']);old=prior('registry_snapshot_server.py','ar_candidate_identity',vars(master))
  with patch.object(master,'known_names_for_ein',return_value=c['reviewed_alternate_names']):
   targets=master.organization_match_target_variants(org.organization_name,org.ein);self.assertEqual(old(row,org.organization_name,targets,org.ein),'reject');self.assertEqual(master.ar_candidate_identity(row,org.organization_name,targets,org.ein),'unconfirmed_scope');self.assertEqual(master.ar_candidate_identity({**row,'ein':'000000000'},org.organization_name,targets,org.ein),'reject');self.assertNotEqual(master.ar_candidate_identity({**row,'type':'Fundraising Counsel'},org.organization_name,targets,org.ein),'unconfirmed_scope')
  with patch.object(master,'known_names_for_ein',return_value=[]):self.assertEqual(master.ar_candidate_identity(row,org.organization_name,[org.organization_name],org.ein),'reject')
 def test_original_internal_spelling_difference_is_reviewed_never_finalized_as_negative(self):
  c=json.loads((ROOT/'lobular-receipt.json').read_bytes());raw=(ROOT/c['path_fixture']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),c['path_sha256']);self.assertEqual(hashlib.sha256((ROOT/c['native_fixture']).read_bytes()).hexdigest(),c['native_sha256'])
  rows=[dict(zip(source.FIELDS,[td.get_text(' ',strip=True)for td in tr.select('td')]))for tr in BeautifulSoup(raw,'html.parser').select('table tbody tr')];row=next(r for r in rows if r['name']==c['source_record_name']);old=prior('registry_snapshot_server.py','ar_full_name_typo_reviewable',vars(master));self.assertFalse(old(row,c['entered_name'],c['ein']));self.assertTrue(master.ar_full_name_typo_reviewable(row,c['entered_name'],c['ein']))
  with patch.object(master,'known_names_for_ein',return_value=[]):self.assertEqual(master.ar_candidate_identity(row,c['entered_name'],[c['entered_name']],c['ein']),'unconfirmed_scope')
  # Mutated inputs are supplemental wrong-entity guards, not new source cases.
  for changed in [{**row,'ein':'000000000'},{**row,'type':'Fundraising Counsel'},{**row,'name':'Labular Breast Cancer Network Inc'},{**row,'name':'Lobular Breast Cancer Alliance Colorado Inc'}]:self.assertFalse(master.ar_full_name_typo_reviewable(changed,c['entered_name'],c['ein']))
if __name__=='__main__':unittest.main()
