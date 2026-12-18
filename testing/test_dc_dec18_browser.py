"""Actual collector DOM code in local Chromium; all network is blocked."""
import html,json,os,subprocess,unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
SOURCE='''<!doctype html><main><button role="tab" id="licensing" aria-selected="true"
aria-controls="panel">Licensing Results (33)</button>
<div role="tabpanel" id="panel" aria-labelledby="licensing" aria-hidden="false">
<table><tbody id="rows"></tbody></table><button role="combobox" id="pageSize"
aria-expanded="false" aria-controls="sizes">25</button><button aria-label="Next page" id="next">Next</button></div>
<div id="sizes" hidden><button role="option" id="hundred">100</button></div></main>
<script>(()=>{
const data=__ROWS__;
function render(n){document.getElementById('rows').replaceChildren();for(const r of data.slice(0,n)){
const tr=document.createElement('tr');for(const [key,cls]of [['identifier','licenseNumber'],['name','licenseeName']]){
const td=document.createElement('td');td.className='mat-column-'+cls;td.textContent=r[key];tr.append(td);}document.getElementById('rows').append(tr);}}
render(25);pageSize.onclick=()=>{pageSize.setAttribute('aria-expanded','true');sizes.hidden=false;};
hundred.onclick=()=>{pageSize.innerText='100';pageSize.setAttribute('aria-expanded','false');sizes.hidden=true;render(33);next.disabled=true;};})();
</script>'''

class Pagination(unittest.TestCase):
    def test_500_distinct_inputs_full_page_read_and_adverse_controls(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        actual=json.loads((ROOT/'testing/fixtures/dc-lorain-pagination-20261218.json').read_bytes())
        step=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').pageStep.toString())"],cwd=ROOT,text=True)
        self.assertEqual(len({x['ein'] for x in roster}),500)
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            context=browser.new_context();context.route('**/*',lambda r:r.abort())
            page=context.new_page()
            # Only the local source HTML is served at the expected origin.
            page.route('https://boss.dc.gov/business/business-license-search',lambda r:r.fulfill(body='<main>LOCAL MODEL</main>',content_type='text/html'))
            page.goto('https://boss.dc.gov/business/business-license-search')
            for item in roster:
                rows=[dict(r) for r in actual['rows']];rows[0]['name']=item['name']
                page.set_content(SOURCE.replace('__ROWS__',json.dumps(rows)))
                args=dict(phase='rows',query=item['name'],operation='discover',expectedCount=33)
                self.assertEqual(page.evaluate(step,args),{'next':'page-size-option'})
                self.assertEqual(page.evaluate(step,{**args,'phase':'page-size-option'}),{'next':'rows'})
                full=page.evaluate(step,args)
                self.assertTrue(full['complete']);self.assertEqual(full['rendered'],rows)
                page.evaluate("document.getElementById('rows').lastChild.remove()")
                self.assertEqual(page.evaluate(step,args),{'waiting':True})
                page.evaluate("document.getElementById('panel').setAttribute('aria-labelledby','wrong')")
                self.assertEqual(page.evaluate(step,args),{'error':'source_licensing_panel_binding_changed'})
            page.set_content(SOURCE.replace('__ROWS__',json.dumps(actual['rows'])))
            self.assertEqual(page.evaluate(step,{**args,'expectedCount':101}),{'waiting':True})
            # A stuck next-page button at size100 must stay inconclusive.
            page.evaluate("pageSize.innerText='100'")
            self.assertEqual(page.evaluate(step,args),{'error':'source_pagination_unverified'})
            context.close();browser.close()

if __name__=='__main__':unittest.main()
