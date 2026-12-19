"""Offline complete-grid checks; all browser network requests are intercepted."""
import copy,json,os,socket,subprocess,time,unittest
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from testing import test_dc_boss_discovery as fixtures
from deployment import dc_boss_discovery as d
import registry_snapshot_server as master

ROOT=Path(__file__).resolve().parents[1]
SEARCH=d.SEARCH
API='https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details'
PAGE='''<html><meta charset="utf-8"><body><h1>LOCAL MODELED PAGINATION — NOT STATE EVIDENCE</h1>
<main><button id="entityApplicantType">Business Name</button>
<input id="searchValue_no_autofill_1"><mat-radio-button>Contains<input type="radio" checked></mat-radio-button>
<button aria-label="Search records" id="search">Search</button>
<button role="tab" id="licenseTab" aria-controls="panel" aria-selected="true">Licensing Results (0)</button>
<div role="tabpanel" id="panel" aria-labelledby="licenseTab" aria-hidden="false"><table><tbody id="rows"></tbody></table>
<mat-paginator><button role="combobox" id="size">25</button><span id="range" style="display:block"></span>
<button aria-label="Previous page" id="previous">Previous</button><button aria-label="Next page" id="next">Next</button></mat-paginator></div>
<div id="choices" hidden><button role="option" id="hundred">100</button></div></main><script>
let all=[],offset=0,size=25,mode='healthy';
const $=id=>document.getElementById(id);
function render(){
 $('rows').replaceChildren();
 const visible=all.slice(offset,offset+size);
 for(const [i,r] of visible.entries()){
  const tr=document.createElement('tr');
  const id=document.createElement('td');id.className='mat-column-licenseNumber';id.innerText=r.licenseNumber;
  const name=document.createElement('td');name.className='mat-column-licenseeName';name.innerText=r.licenseeName;
  if(mode==='changed'&&offset>=100&&i===0)name.innerText+=' OTHER ENTITY';
  tr.append(id,name);$('rows').append(tr);
 }
 $('range').innerText=(all.length?offset+1:0)+' – '+Math.min(offset+size,all.length)+' of '+all.length;
 $('previous').disabled=offset===0;$('next').disabled=offset+size>=all.length;
}
$('search').onclick=async()=>{
 const body=await (await fetch('''+json.dumps(API)+''',{method:'POST',body:JSON.stringify({searchValue:$('searchValue_no_autofill_1').value})})).json();
 all=body.data.licensingResults;offset=0;mode=body.testMode||'healthy';
 $('licenseTab').innerText='Licensing Results ('+all.length+')';render();
};
$('size').onclick=()=>{$('size').setAttribute('aria-expanded','true');$('size').setAttribute('aria-controls','choices');$('choices').hidden=false;};
$('hundred').onclick=()=>{size=100;offset=0;$('size').innerText='100';$('size').setAttribute('aria-expanded','false');$('choices').hidden=true;render();};
$('next').onclick=()=>{if(mode==='stalled')return;offset+=size;render();};
$('previous').onclick=()=>{offset=Math.max(0,offset-size);render();};
</script></body></html>'''

def rows_for(item,count=201,match=True):
    rows=[]
    for i in range(count):
        row=fixtures.row('Unrelated Public Business '+str(i))
        row.update(licenseId=f'{i:08x}-0000-4000-8000-000000000001',licenseNumber=str(700000000000+i),
                   licenseActivity='General Business',licenseMultipleActivties=None)
        rows.append(row)
    if match:
        rows[-1].update(licenseeName=item['name'],licenseActivity='Charitable Solicitation')
    return rows

class CompletePagination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_text(encoding='utf-8'))
        assert len(cls.roster)==len({x['ein'] for x in cls.roster})==500
        cls.step=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').pageStep.toString())"],cwd=ROOT,text=True)
        cls.public=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').publicRows.toString())"],cwd=ROOT,text=True)
        cls.p=sync_playwright().start();cls.browser=cls.p.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.p.stop()

    def context(self):
        ctx=self.browser.new_context();self.addCleanup(ctx.close)
        state={'body':None,'requests':[]}
        def route(r):
            state['requests'].append(r.request.url)
            if r.request.url==SEARCH:return r.fulfill(status=200,content_type='text/html',body=PAGE)
            if r.request.url==API:return r.fulfill(status=200,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'},body=json.dumps(state['body']))
            raise AssertionError('Unexpected network request: '+r.request.url)
        ctx.route('**/*',route)
        return ctx.new_page(),state

    def read_grid(self,page,body):
        page.goto(SEARCH)
        page.locator('#searchValue_no_autofill_1').fill('Local reviewed name')
        page.locator('#search').click()
        page.locator('#licenseTab').get_by_text('Licensing Results ('+str(len(body['data']['licensingResults']))+')',exact=True).wait_for(timeout=2000)
        expected=page.evaluate(self.public,body)
        rendered=[];phase='licensing';next_clicks=0
        for _ in range(80):
            out=page.evaluate(self.step,dict(phase=phase,operation='discover',query='Local reviewed name',
                expectedCount=len(expected),pageOffset=len(rendered)))
            self.assertNotIn('error',out,str(dict(out=out,phase=phase,offset=len(rendered),
                paginator=page.locator('mat-paginator').inner_text())))
            if out.get('page'):
                self.assertEqual(out['offset'],len(rendered))
                chunk=[dict(identifier=r['licenseNumber'],name=r['licenseeName']) for r in expected[len(rendered):len(rendered)+len(out['rendered'])]]
                if out['rendered']!=chunk:return {'mismatch':True,'offset':len(rendered)}
                rendered+=out['rendered']
                if not out['hasNext']:return {'rendered':rendered,'next_clicks':next_clicks}
                phase='page-next'
            elif out.get('complete'):return {'rendered':out.get('rendered',[]),'next_clicks':next_clicks}
            elif out.get('next'):
                if phase=='page-next':next_clicks+=1
                phase=out['next']
        return {'stalled':True,'rendered_count':len(rendered)}

    def test_500_distinct_organizations_require_late_page_match_and_complete_master_receipt(self):
        page,state=self.context();proof=[]
        with patch.object(socket.socket,'connect',side_effect=AssertionError('No live network in offline master checks')):
            for n,item in enumerate(self.roster):
                rows=rows_for(item)
                body=dict(succeeded=True,messages=[],data=dict(businessResults=[],licensingResults=rows))
                state['body']=body
                result=self.read_grid(page,body)
                self.assertEqual(len(result['rendered']),201)
                self.assertEqual(result['next_clicks'],2)
                self.assertEqual(result['rendered'][-1]['name'],item['name'])
                s=fixtures.scope(name=item['name'],ein=item['ein'])
                receipts,targets=d.searches(s,fixtures.searches(s,rows),master=master)
                self.assertEqual(len(receipts[0]['rows']),201)
                self.assertEqual([r['licenseeName'] for r in targets],[item['name']])
                short=fixtures.searches(s,rows);short['receipts'][0]['rows']=rows[:100]
                with self.assertRaises(ValueError):d.searches(s,short,master=master)
                proof.append(dict(ein=item['ein'],name=item['name'],verified_rows=201,late_page_match=True,truncated_receipt_rejected=True))
                if (n+1)%100==0:print('OFFLINE_DC_PAGINATED_ORGS='+str(n+1),flush=True)
        self.assertTrue(set(state['requests']).issubset({SEARCH,API}))
        if os.environ.get('CC_DC_PAGINATION_PROOF'):
            Path(os.environ['CC_DC_PAGINATION_PROOF']).write_text(json.dumps(dict(passed=True,distinct_organizations=500,live_searches=0,rows=proof),indent=2),encoding='utf-8')

    def test_reported_1014_row_response_and_later_page_changes_and_stalls(self):
        page,state=self.context()
        actual=json.loads(Path(os.environ['CC_DC_PHA_RESPONSE']).read_text(encoding='utf-8'))
        state['body']=actual
        result=self.read_grid(page,actual)
        self.assertEqual(len(result['rendered']),1014);self.assertEqual(result['next_clicks'],10)
        for mode in ['changed','stalled']:
            body=dict(succeeded=True,messages=[],testMode=mode,data=dict(businessResults=[],licensingResults=rows_for(self.roster[0])))
            # testMode is fixture-only, stripped from the reader envelope.
            state['body']=body
            result=self.read_grid(page,body)
            self.assertTrue(result.get('mismatch') if mode=='changed' else result.get('stalled'))

    def test_empty_and_completed_no_charity_grids_do_not_invent_matches(self):
        page,state=self.context()
        # Empty grids use the existing production no-record DOM contract;
        # the paginated adverse control here returns only unrelated businesses.
        rows=rows_for(self.roster[0],match=False)
        body=dict(succeeded=True,messages=[],data=dict(businessResults=[],licensingResults=rows));state['body']=body
        result=self.read_grid(page,body);self.assertEqual(len(result['rendered']),201)
        s=fixtures.scope(name=self.roster[0]['name'],ein=self.roster[0]['ein'])
        _,targets=d.searches(s,fixtures.searches(s,rows),master=master);self.assertEqual(targets,[])

