"""Actual returned forms, completed negatives and a positive contrast.

The query remains failed. Only separate original, completed literal empty
searches can cover it; source rows/pixels and query completion are unchanged.
"""
import ast,hashlib,json,re,subprocess,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock,patch
from urllib.parse import parse_qs,urlsplit,urlencode
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import registry_snapshot_server as master
ROOT=Path(__file__).parent/'fixtures/ar-form-return-20261225'

class ARFormReturn(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(headless=True,executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe',proxy={'server':'http://127.0.0.1:9'})
 @classmethod
 def tearDownClass(cls):cls.browser.close();cls.pw.stop()

 def test_three_original_form_returns_and_actual_followup_results(self):
  cases=json.loads((ROOT/'receipts.json').read_bytes());self.assertEqual(len({c['ein']for c in cases}),3)
  for case in cases:
   returned,prefix=case['returned'],case['prefix']
   for source in [returned,prefix]:
    for extension in ['html','png']:
     self.assertEqual(hashlib.sha256((ROOT/source[extension]).read_bytes()).hexdigest(),source[extension+'_sha256'])
   redirects=json.loads((ROOT/returned['redirect']).read_bytes())['events'];self.assertTrue(any(x['redirect_from']['status']==302 and x['redirect_from']['location']==returned['source_url']for x in redirects))
   context=self.browser.new_context();context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',headers={'Content-Security-Policy':"default-src 'none'"},body=(ROOT/returned['html']).read_bytes())if route.request.url==returned['source_url']else route.abort());page=context.new_page();page.goto(returned['source_url']);self.assertTrue(master.ar_returned_search_form(page))
   soup=BeautifulSoup((ROOT/prefix['html']).read_bytes(),'html.parser')
   for tag in soup(['script','style']):tag.decompose()
   empty=[prefix['query']]if'No Results Found'in soup.get_text(' ',strip=True)else[]
   cover=master.ar_empty_query_cover_for_form(returned['query'],empty)
   if case['ein']=='300580814':self.assertEqual(cover,'');self.assertIn('Current',soup.get_text(' ',strip=True))
   else:self.assertEqual(cover,prefix['query'])
   context.close()

 def test_original_hall_path_prior_inconclusive_candidate_completed_negative(self):
  fixture=json.loads((ROOT/'hall-full-path.json').read_bytes());org=fixture['organization'];sources={r['query']:r for r in fixture['source_queries']};self.assertEqual(len(sources),6);form=next(r for r in sources.values()if r['redirect']);missing=[]
  text=subprocess.check_output(['git','show','132c1fc:registry_snapshot_server.py'],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='search_ar_precise');environment=dict(vars(master));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-form-completion','exec'),environment)
  for lookup,fixed in [(environment['search_ar_precise'],False),(master.search_ar_precise,True)]:
   context=self.browser.new_context()
   # Playwright fulfill(302) follows its redirect outside ordinary routing.
   # Native HAR redirect replay re-enters routing and prevents live source I/O.
   har=tempfile.NamedTemporaryFile(suffix='.har',delete=False);har.close()
   entries=[]
   for url,status,headers,body in [
    ('https://sos-corp-search.ark.org/charity/results?'+urlencode({'name':form['query']}),302,[{'name':'Location','value':form['url']}],''),
    (form['url'],200,[{'name':'Content-Type','value':'text/html'}],(ROOT/form['html']).read_text(encoding='utf8'))]:
    entries.append({'request':{'url':url,'method':'GET','headers':[]},'response':{'status':status,'headers':headers,'content':{'mimeType':'text/html','text':body}}})
   Path(har.name).write_text(json.dumps({'log':{'version':'1.2','creator':{'name':'own-source-offline-replay','version':'1'},'entries':entries}}),encoding='utf8')
   context.route_from_har(har.name,not_found='abort')
   def route(request):
    if request.request.resource_type!='document':request.abort();return
    term=parse_qs(urlsplit(request.request.url).query).get('name',[''])[0]
    if not term:source=form
    elif term not in sources:missing.append(term);request.abort();return
    else:source=sources[term]
    if term and source['redirect']:request.fallback();return
    raw=(ROOT/source['html']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),source['html_sha256']);request.fulfill(status=200,content_type='text/html',headers={'Content-Security-Policy':"script-src 'none'; connect-src 'none'"},body=raw)
   context.route('**/*',route);page=context.new_page();observed=[]
   with patch.object(master,'known_names_for_ein',side_effect=lambda ein:org['aliases']if re.sub(r'\D','',ein or'')==org['ein']else[]),patch.object(master,'initial_source_call',side_effect=lambda state,fn,*a,**kw:fn(*a,**kw)):
    environment['known_names_for_ein']=master.known_names_for_ein
    environment['initial_source_call']=master.initial_source_call
    result=lookup(page,master.checker.Organization(org['name'],org['ein']),_query_observations=observed)
   self.assertFalse(missing)
   if fixed:
    self.assertEqual(result.status,master.checker.STATUS_NOT_REGISTERED,str((result.error,observed)));self.assertTrue(result.success);first=next(o for o in observed if o['query']==org['name']);self.assertEqual(first['result_read'],'unbound');self.assertEqual(first['covered_by_complete_empty_query'],'HALL OF GIANTS');self.assertNotIn(org['name'],result.queries_completed)
   else:self.assertNotEqual(result.status,master.checker.STATUS_NOT_REGISTERED);self.assertFalse(result.success)
   context.close();Path(har.name).unlink()

 def test_unrelated_weak_or_missing_empty_proof_does_not_cover_form_return(self):
  # Supplemental mutated controls only, never counted as source organizations.
  for prefix in [[],['HALL'],['THE'],['DIFFERENT ORGANIZATION'],[None]]:self.assertEqual(master.ar_empty_query_cover_for_form('HALL OF GIANTS - THE ENTREPRENEURS THAT MADE AMERICA INC.',prefix),'')
  field=MagicMock();field.count.return_value=1;field.input_value.return_value='still entered'
  self.assertFalse(master.ar_returned_search_form(SimpleNamespace(url='https://sos-corp-search.ark.org/charity',locator=lambda _:field)))
  field.input_value.return_value=''
  for url in ['https://example.org/charity','http://sos-corp-search.ark.org/charity','https://sos-corp-search.ark.org/charity/results?name=x']:
   self.assertFalse(master.ar_returned_search_form(SimpleNamespace(url=url,locator=lambda _:field)))

if __name__=='__main__':unittest.main()
