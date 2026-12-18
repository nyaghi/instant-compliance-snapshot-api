"""Complete literal coverage and ordinary same-page BOSS navigation; offline only."""
import copy,json,os,subprocess,unittest
from pathlib import Path
from playwright.sync_api import sync_playwright
import registry_snapshot_server as m
from testing import test_dc_boss_discovery_browser as b

ROOT=Path(__file__).resolve().parents[1]

class Plans(unittest.TestCase):
 def test_reported_seven_queries_become_three_with_every_original_literal_covered(self):
  f=json.loads((ROOT/'testing/fixtures/dc-ywca-plan-20261218.json').read_text(encoding='utf-8'))
  plan,coverage=m.dc_boss_contains_plan(f['original_terms'],reviewed_names=f['reviewed_names'])
  self.assertEqual(plan,f['new_plan']);self.assertEqual(len(f['baseline_plan']),7)
  self.assertEqual(set().union(*(set(x) for x in coverage.values())),set(f['original_terms']))
  for query,names in coverage.items():
   for name in names:self.assertIn(query.casefold(),name.casefold())

 def test_no_initialism_guess_punctuation_or_word_order_equivalence(self):
  for names in [['GLOBAL Relief','Global Relief Foundation'],['Al-Ayn Fund','Al Ayn Fund'],['Alpha Beta','Beta Alpha'],['ABCD Bee Charity Development','ABCD Bee']]:
   self.assertEqual(m.dc_boss_contains_plan(names,reviewed_names=names),m.dc_boss_contains_plan(names))
  plan,coverage=m.dc_boss_contains_plan(['ABCD Relief','Alpha Beta Charity Development','Alpha Beta'],reviewed_names=['ABCD Relief','Alpha Beta Charity Development'])
  self.assertEqual(set().union(*(set(x) for x in coverage.values())),{'ABCD Relief','Alpha Beta Charity Development','Alpha Beta'})

class SourceReuse(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.step=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').pageStep.toString())"],cwd=ROOT,text=True)
  cls.p=sync_playwright().start();cls.browser=cls.p.chromium.launch(headless=True)
 @classmethod
 def tearDownClass(cls):cls.browser.close();cls.p.stop()
 run_search=b.ActualChromiumDiscovery.run_search

 def test_500_distinct_orgs_reuse_form_and_source_back_with_no_extra_document_loads(self):
  roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len(roster),500);self.assertEqual(len({x['ein'] for x in roster}),500)
  needle="document.querySelector('main').replaceChildren();const main=document.querySelector('main');"
  replacement="const form=document.querySelector('main'),main=document.createElement('main');form.replaceWith(main);const back=document.createElement('button');back.innerText='Back';back.onclick=()=>{main.replaceWith(form);history.pushState({},'', '/business/business-license-search');};main.append(back);"
  self.assertIn(needle,b.SOURCE);source=b.SOURCE.replace(needle,replacement)
  context=self.browser.new_context();self.addCleanup(context.close)
  state={'item':None,'documents':0,'queries':[]}
  def route(r):
   if r.request.url==b.SEARCH:
    state['documents']+=1;return r.fulfill(status=200,content_type='text/html; charset=utf-8',body=source)
   if r.request.url==b.API and r.request.method=='OPTIONS':
    return r.fulfill(status=204,headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Content-Type','Access-Control-Allow-Methods':'POST'})
   if r.request.url==b.API:
    q=r.request.post_data_json;state['queries'].append(q)
    body=copy.deepcopy(b.FIXTURE['search']);row=body['data']['licensingResults'][0];row['licenseeName']=state['item']['name']
    if q['searchType']=='LicenseNumber':row['licenseNumber']=q['searchValue']
    return r.fulfill(status=200,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'},body=json.dumps(body))
   raise AssertionError('Unexpected external request')
  context.route('**/*',route);page=context.new_page()
  for org in roster:
   state['item']=org;page.goto(b.SEARCH)
   for query in [org['name'],org['name'][:max(3,len(org['name'])//2)]]:
    result=self.run_search(page,query);self.assertEqual(result['rendered'][0]['name'],org['name'])
   for number in ['400220000271','400220000272']:
    target=dict(identifier=number,name=org['name'],license_id='52201114-3552-4e19-83da-d4ba86be7f0c')
    self.assertEqual(self.run_search(page,number,'inspect',target)['next'],'detail')
    detail=page.evaluate(self.step,dict(phase='detail',query=number,operation='inspect',target=target))
    self.assertEqual(detail['url'],b.DETAIL);self.assertIn(number,detail['public_text']);self.assertIn(org['name'],detail['public_text'])
  self.assertEqual(state['documents'],500);self.assertEqual(len(state['queries']),2000)
  if os.getenv('CC_DC_REUSE_PROOF'):
   Path(os.environ['CC_DC_REUSE_PROOF']).write_text(json.dumps(dict(passed=True,state='DC',distinct_organizations=500,local_documents=500,complete_search_and_detail_submissions=2000,live_requests=0,ordinary_source_back_tested=True)),encoding='utf-8')

 def test_missing_or_ambiguous_back_and_verification_never_trigger_other_navigation(self):
  context=self.browser.new_context();self.addCleanup(context.close)
  context.route('**/*',lambda r:r.fulfill(status=200,content_type='text/html',body='<main></main>'))
  page=context.new_page();page.goto(b.DETAIL)
  for html,want in [('<main>Detail</main>','source_return_navigation_unavailable'),('<button>Back</button><button>Back</button>','source_return_navigation_unavailable'),('<p>User validation required</p><button>Back</button>','source_verification_required')]:
   page.set_content(html);out=page.evaluate(self.step,dict(phase='type',query='400220000271',operation='inspect'))
   self.assertEqual(out,{'error':want});self.assertEqual(page.url,b.DETAIL)

if __name__=='__main__':unittest.main()
