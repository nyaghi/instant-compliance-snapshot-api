"""Real Chromium DOM/form execution; every source URL is intercepted locally."""
import copy,html,json,os,subprocess,time,unittest
from pathlib import Path
from playwright.sync_api import sync_playwright
from testing.test_dc_boss_discovery import FIXTURE

ROOT=Path(__file__).resolve().parents[1]
SEARCH='https://boss.dc.gov/business/business-license-search'
API='https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details'
DETAIL='https://boss.dc.gov/licensing/license-details'
JS=r'''
const select=document.getElementById('entityApplicantType'),options=document.getElementById('options');
select.onclick=()=>{options.hidden=false;};
for(const option of options.children)option.onclick=()=>{select.innerText=option.innerText;options.hidden=true;};
document.getElementById('search').onclick=async()=>{
 const name=document.getElementById('searchValue_no_autofill_1').value;
 const type=select.innerText==='Business Name'?'BusinessName':'LicenseNumber';
 const comparison=document.querySelector('input[type=radio]:checked').value;
 document.getElementById('progress').hidden=false;
 const response=await fetch('https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',{
  method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({searchType:type,searchValue:name,matchType:comparison,token:''})});
 const data=(await response.json()).data.licensingResults;
 document.getElementById('licenseTab').innerText='Licensing Results\n('+data.length+')';
 const tbody=document.getElementById('rows');tbody.replaceChildren();
 for(const row of data){
  const tr=document.createElement('tr'),number=document.createElement('td'),name=document.createElement('td'),a=document.createElement('a');
  number.className='mat-column-licenseNumber';number.textContent=row.licenseNumber;
  name.className='mat-column-licenseeName';a.href='#';a.textContent=row.licenseeName;
  a.onclick=event=>{event.preventDefault();history.pushState({},'', '/licensing/license-details');
   document.querySelector('main').replaceChildren();const main=document.querySelector('main');
   const heading=document.createElement('h2');heading.innerText='License Information';main.append(heading);
   const fields={'Licensee':row.licenseeName,'Trade Name':'N/A','License Category':'Charitable Services',
    'License Activity':'Charitable Solicitation','License Number':row.licenseNumber,
    'Premise Address':row.licenseeAddress.fullAddress,'License Status':'Expired - Enforcement','Issue Date':'01/23/2022','Expiration Date':'01/31/2024'};
   for(const [key,value]of Object.entries(fields)){const label=document.createElement('p'),text=document.createElement('p');label.innerText=key;text.innerText=value;main.append(label,text);}
   const end=document.createElement('h2');end.innerText='Licensee Information';main.append(end);
  };
  name.append(a);tr.append(number,name);tbody.append(tr);
 }
 if(!data.length){const tr=document.createElement('tr'),td=document.createElement('td');td.innerText='No Records Found';tr.append(td);tbody.append(tr);}
 document.getElementById('progress').hidden=true;
};
document.getElementById('licenseTab').onclick=()=>{document.getElementById('licenseTab').setAttribute('aria-selected','true');document.getElementById('panel').setAttribute('aria-hidden','false');document.getElementById('panel').hidden=false;};
'''
SOURCE='''<!doctype html><html><body><h1>LOCAL MODELED FIXTURE — NOT STATE EVIDENCE</h1><main>
<button id="entityApplicantType" role="combobox">Business Name</button><div id="options" hidden>
<button role="option">Business Name</button><button role="option">License Number</button></div>
<input id="searchValue_no_autofill_1"><mat-radio-button><label><input type="radio" name="compare" value="Contains" checked>Contains</label></mat-radio-button>
<mat-radio-button><label><input type="radio" name="compare" value="Exact">Exact Match</label></mat-radio-button>
<button id="search" aria-label="Search records">Search</button><div role="progressbar" id="progress" hidden></div>
<button role="tab" id="licenseTab" aria-selected="false" aria-controls="panel">Licensing Results (0)</button>
<div role="tabpanel" id="panel" aria-labelledby="licenseTab" aria-hidden="true" hidden><table><tbody id="rows"></tbody></table></div></main><script>'''+JS+'</script></body></html>'

class ActualChromiumDiscovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.step=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').pageStep.toString())"],cwd=ROOT,text=True)
        cls.p=sync_playwright().start();cls.browser=cls.p.chromium.launch(headless=True)
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.p.stop()

    def run_search(self,page,name,operation='discover',target=None,count=1):
        phase='type'
        for _ in range(8):
            out=page.evaluate(self.step,dict(phase=phase,query=name,operation=operation,target=target))
            self.assertNotIn('error',out);phase=out.get('next',phase)
            if phase=='response':break
        self.assertEqual(phase,'response')
        page.locator('#progress').wait_for(state='hidden',timeout=1500)
        for _ in range(4):
            out=page.evaluate(self.step,dict(phase='licensing',query=name,operation=operation,target=target,expectedCount=count))
            if out.get('complete') or out.get('next')=='detail':return out
        self.fail('Local source result did not complete')

    def test_500_recorded_organizations_business_contains_and_exact_license_forms_no_live_requests(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({x['ein'] for x in roster}),500)
        context=self.browser.new_context();self.addCleanup(context.close)
        state={'item':None,'requests':[],'searches':[]}
        def route(r):
            state['requests'].append(r.request.url)
            if r.request.url==SEARCH:
                return r.fulfill(status=200,content_type='text/html; charset=utf-8',body=SOURCE)
            if r.request.method=='OPTIONS' and r.request.url==API:
                return r.fulfill(status=204,headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Content-Type','Access-Control-Allow-Methods':'POST'})
            if r.request.url==API:
                query=r.request.post_data_json;state['searches'].append(query)
                body=copy.deepcopy(FIXTURE['search']);body['data']['licensingResults'][0]['licenseeName']=state['item']['name']
                return r.fulfill(status=200,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'},body=json.dumps(body))
            raise AssertionError('Unexpected external request: '+r.request.url)
        context.route('**/*',route);page=context.new_page()
        for i,item in enumerate(roster):
            state['item']=item;page.goto(SEARCH)
            result=self.run_search(page,item['name'])
            self.assertEqual(result['rendered'],[{'identifier':'400220000271','name':item['name']}])
            self.assertEqual(state['searches'][-1],dict(searchType='BusinessName',searchValue=item['name'],matchType='Contains',token=''))
            target=dict(identifier='400220000271',name=item['name'],license_id='52201114-3552-4e19-83da-d4ba86be7f0c')
            out=self.run_search(page,target['identifier'],'inspect',target)
            self.assertEqual(out['next'],'detail')
            observed=page.evaluate(self.step,dict(phase='detail',query=target['identifier'],operation='inspect',target=target))
            self.assertEqual(observed['url'],DETAIL);self.assertIn(item['name'],observed['public_text'])
            self.assertEqual(state['searches'][-1]['matchType'],'Exact')
            if (i+1)%100==0:print('CHROMIUM_LOCAL_DC_ORGS='+str(i+1),flush=True)
        self.assertEqual(len(state['searches']),1000)
        self.assertTrue(set(state['requests']).issubset({SEARCH,API}))

    def test_source_verification_notice_stops_before_submission(self):
        context=self.browser.new_context();self.addCleanup(context.close)
        context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',body='<p>User validation required to continue</p>'+SOURCE))
        page=context.new_page();page.goto(SEARCH)
        result=page.evaluate(self.step,dict(phase='type',query='Scholarly',operation='discover'))
        self.assertEqual(result,{'error':'source_verification_required'})

    def test_500_boundary_whitespace_rows_match_actual_rendered_cells_and_selected_links(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({x['ein'] for x in roster}),500)
        public_rows=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').publicRows.toString())"],cwd=ROOT,text=True)
        context=self.browser.new_context();self.addCleanup(context.close)
        state={'item':None,'body':None,'requests':[]}
        def route(r):
            state['requests'].append(r.request.url)
            if r.request.url==SEARCH:return r.fulfill(status=200,content_type='text/html; charset=utf-8',body=SOURCE)
            if r.request.url==API and r.request.method=='OPTIONS':
                return r.fulfill(status=204,headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Content-Type','Access-Control-Allow-Methods':'POST'})
            if r.request.url==API:
                state['body']=copy.deepcopy(FIXTURE['search'])
                state['body']['data']['licensingResults'][0]['licenseeName']=' \t'+state['item']['name']+' \n'
                return r.fulfill(status=200,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'},body=json.dumps(state['body']))
            raise AssertionError('Unexpected external request: '+r.request.url)
        context.route('**/*',route);page=context.new_page()
        for item in roster:
            state['item']=item;page.goto(SEARCH)
            result=self.run_search(page,item['name'])
            rows=page.evaluate(public_rows,state['body'])
            self.assertEqual(result['rendered'],[dict(identifier=r['licenseNumber'],name=r['licenseeName']) for r in rows])
            self.assertEqual(rows[0]['licenseeName'],item['name'])
            target=dict(identifier=rows[0]['licenseNumber'],name=rows[0]['licenseeName'],license_id=rows[0]['licenseId'])
            selected=self.run_search(page,target['identifier'],'inspect',target)
            self.assertEqual(selected['next'],'detail')
            detail=page.evaluate(self.step,dict(phase='detail',query=target['identifier'],operation='inspect',target=target))
            self.assertIn(item['name'],detail['public_text'])
        self.assertTrue(set(state['requests']).issubset({SEARCH,API}))

    def test_500_real_forms_accept_disabled_pagers_but_reject_remaining_pages_and_count_changes(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({x['ein'] for x in roster}),500)
        observed=json.loads((ROOT/'testing/fixtures/dc-boss-disabled-pagination.json').read_bytes())
        panel=observed['panels'][0]
        next_button=next(b for b in panel['controls'] if b['label']=='Next page')
        self.assertIs(next_button['disabled'],True);self.assertEqual(len(panel['rows']),7)
        old_source=subprocess.check_output(['git','show','4f395a4:deployment/staging_connector/dc-boss-discovery.js'],cwd=ROOT,text=True)
        old_step=old_source[old_source.index('function pageStep('):old_source.index('\n function publicRows(')].strip()
        context=self.browser.new_context();self.addCleanup(context.close)
        state={'item':None,'empty':False,'requests':[]}
        def route(r):
            if r.request.url==SEARCH:return r.fulfill(status=200,content_type='text/html; charset=utf-8',body=SOURCE)
            if r.request.url==API and r.request.method=='OPTIONS':
                return r.fulfill(status=204,headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Content-Type','Access-Control-Allow-Methods':'POST'})
            if r.request.url==API:
                state['requests'].append(r.request.post_data_json)
                body=copy.deepcopy(FIXTURE['search']);rows=[]
                if not state['empty']:
                    for i,identifier in enumerate(panel['rows']):
                        row=copy.deepcopy(FIXTURE['search']['data']['licensingResults'][0])
                        row.update(licenseNumber=identifier,licenseId=f'00000000-0000-0000-0000-{i+1:012d}',
                            licenseeName=state['item']['name'] if i==0 else 'LOCAL MODELED UNRELATED '+str(i))
                        rows.append(row)
                body['data']['licensingResults']=rows
                return r.fulfill(status=200,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'},body=json.dumps(body))
            raise AssertionError('Unexpected external request: '+r.request.url)
        context.route('**/*',route);page=context.new_page();page.goto(SEARCH)
        page.evaluate('''markup => {const host=document.createElement('div');host.innerHTML=markup;document.getElementById('panel').append(host);}''',next_button['html'])
        proof=[]
        for item in roster:
            state.update(item=item,empty=False)
            page.evaluate("() => {const b=document.querySelector('[aria-label=\"Next page\"]');b.disabled=true;b.removeAttribute('aria-disabled');}")
            result=self.run_search(page,item['name'],count=7)
            self.assertEqual(len(result['rendered']),7)
            self.assertEqual(result['rendered'][0]['name'],item['name'])
            self.assertEqual(state['requests'][-1]['searchValue'],item['name'])
            args=dict(phase='rows',query=item['name'],operation='discover',target=None,expectedCount=7)
            self.assertEqual(page.evaluate(old_step,args),{'error':'source_pagination_unverified'})
            page.evaluate("() => document.querySelector('[aria-label=\"Next page\"]').disabled=false")
            self.assertEqual(page.evaluate(self.step,args),{'error':'source_pagination_unverified'})
            page.evaluate("() => document.querySelector('[aria-label=\"Next page\"]').setAttribute('aria-disabled','true')")
            self.assertEqual(page.evaluate(self.step,args)['count'],7)
            args['expectedCount']=8
            self.assertEqual(page.evaluate(self.step,args),{'waiting':True})
            page.evaluate("() => {const b=document.querySelector('[aria-label=\"Next page\"]');b.disabled=true;b.removeAttribute('aria-disabled');}")
            state['empty']=True
            self.assertEqual(self.run_search(page,item['name'],count=0),dict(complete=True,count=0,url=SEARCH))
            args['expectedCount']=0
            page.evaluate("() => document.querySelector('[aria-label=\"Next page\"]').disabled=false")
            self.assertEqual(page.evaluate(self.step,args),{'error':'source_pagination_unverified'})
            proof.append(dict(name=item['name'],ein=item['ein'],actual_form_queries=2,complete_positive=True,
                complete_negative=True,old_disabled_pager_rejection=True,enabled_positive_and_empty_pagers_rejected=True,
                changed_count_rejected=True,aria_disabled_supported=True))
        self.assertEqual(len(state['requests']),1000)
        if os.environ.get('CC_DC_BOSS_PAGINATION_PROOF'):
            Path(os.environ['CC_DC_BOSS_PAGINATION_PROOF']).write_text(json.dumps(dict(passed=True,state='DC',
                distinct_organizations=500,live_searches=0,actual_Chromium_form_submissions=1000,
                actual_disabled_control_fixture=True,source_count_and_identity_guards_preserved=True,rows=proof),indent=2),encoding='utf-8')

    def test_500_selected_licensing_panels_ignore_retained_business_panels_but_keep_binding_and_count_guards(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({x['ein'] for x in roster}),500)
        old_source=subprocess.check_output(['git','show','09be09f:deployment/staging_connector/dc-boss-discovery.js'],cwd=ROOT,text=True)
        old_step=old_source[old_source.index('function pageStep('):old_source.index('\n function publicRows(')].strip()
        context=self.browser.new_context();self.addCleanup(context.close)
        context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',body=SOURCE))
        page=context.new_page();page.goto(SEARCH)
        # Reproduce retained transition DOM using the actual BOSS tab/panel
        # identity attributes. The retention condition is a controlled model,
        # not a claim that a historical compositor cause has been proven.
        observed=json.loads((ROOT/'testing/fixtures/dc-boss-panel-contract.json').read_bytes())
        self.assertTrue(any('aria-controls="mat-tab-content-0-1"' in x['html'] for x in observed['tabs']))
        self.assertTrue(any(x['id']=='mat-tab-content-0-1' and x['labelledby']=='mat-tab-label-0-1' for x in observed['panels']))
        page.evaluate('''() => {
          const tab=document.getElementById('licenseTab'),panel=document.getElementById('panel');
          tab.id='mat-tab-label-0-1';tab.setAttribute('aria-controls','mat-tab-content-0-1');
          tab.setAttribute('aria-selected','true');panel.id='mat-tab-content-0-1';
          panel.setAttribute('aria-labelledby',tab.id);panel.setAttribute('aria-hidden','false');panel.hidden=false;
          const outgoing=document.createElement('div');outgoing.id='mat-tab-content-0-0';
          outgoing.setAttribute('role','tabpanel');outgoing.setAttribute('aria-hidden','true');
          outgoing.setAttribute('aria-labelledby','mat-tab-label-0-0');outgoing.style.transform='translateX(-200%)';
          outgoing.innerHTML='<table><tr><td class="mat-column-licenseNumber">999999999999</td><td class="mat-column-licenseeName">WRONG BUSINESS PANEL</td></tr></table>';
          document.querySelector('main').append(outgoing);
        }''')
        proof=[]
        for item in roster:
            page.evaluate('''name => {
              const panel=document.getElementById('mat-tab-content-0-1'),tab=document.getElementById('mat-tab-label-0-1');
              panel.setAttribute('aria-labelledby',tab.id);panel.setAttribute('aria-hidden','false');
              tab.innerText='Licensing Results\\n(1)';
              const rows=document.getElementById('rows');rows.innerHTML='<tr><td class="mat-column-licenseNumber">400220000271</td><td class="mat-column-licenseeName"><a></a></td></tr>';
              rows.querySelector('a').textContent=name;
            }''',item['name'])
            args=dict(phase='rows',query=item['name'],operation='discover',target=None,expectedCount=1)
            good=page.evaluate(self.step,args)
            self.assertEqual(good['rendered'],[dict(identifier='400220000271',name=item['name'])])
            self.assertEqual(page.evaluate(old_step,args),{'waiting':True})
            page.evaluate("() => document.getElementById('mat-tab-content-0-1').setAttribute('aria-labelledby','other-tab')")
            self.assertEqual(page.evaluate(self.step,args),{'error':'source_licensing_panel_binding_changed'})
            page.evaluate("() => {const p=document.getElementById('mat-tab-content-0-1');p.setAttribute('aria-labelledby','mat-tab-label-0-1');p.setAttribute('aria-hidden','true');}")
            self.assertEqual(page.evaluate(self.step,args),{'waiting':True})
            page.evaluate("() => {document.getElementById('mat-tab-content-0-1').setAttribute('aria-hidden','false');document.getElementById('rows').innerHTML='<tr><td>No Records Found</td></tr>';document.getElementById('mat-tab-label-0-1').innerText='Licensing Results (0)';}")
            args['expectedCount']=0
            self.assertEqual(page.evaluate(self.step,args),dict(complete=True,count=0,url=SEARCH))
            self.assertEqual(page.evaluate(old_step,args),{'waiting':True})
            page.evaluate("() => {const p=document.getElementById('mat-tab-content-0-1');p.parentElement.append(p.cloneNode(true));}")
            self.assertEqual(page.evaluate(self.step,args),{'error':'source_licensing_panel_binding_changed'})
            page.evaluate("() => document.querySelectorAll('[id=mat-tab-content-0-1]')[1].remove()")
            args['expectedCount']=1
            self.assertEqual(page.evaluate(self.step,args),{'waiting':True})
            proof.append(dict(name=item['name'],ein=item['ein'],positive_bound=True,complete_negative_bound=True,
                              old_build_waits=True,wrong_panel_hidden_duplicate_and_count_rejected=True))
        if os.environ.get('CC_DC_BOSS_PANEL_PROOF'):
            Path(os.environ['CC_DC_BOSS_PANEL_PROOF']).write_text(json.dumps(dict(passed=True,state='DC',
                distinct_organizations=500,live_searches=0,actual_Chromium=True,
                conditions='Controlled retained outgoing Business Results DOM; actual observed BOSS identity attributes',
                historical_compositor_cause_proven=False,rows=proof),indent=2),encoding='utf-8')

if __name__=='__main__':unittest.main()
