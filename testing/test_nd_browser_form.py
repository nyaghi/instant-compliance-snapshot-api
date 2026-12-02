"""Exercise the shipped Chrome content script on a local FirstStop-shaped form."""
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright
from deployment.nd_browser import SOURCE

HTML = """<main><h1>Charitable Organizations Search</h1><input placeholder="Search by name">
<label><input type=radio checked>Contains</label><label><input type=radio>Starts with</label>
<label><input type=checkbox>Active entities only</label><button aria-label="Execute search" aria-disabled="true" aria-invalid="true">Search</button><section></section>
<script>
const input=document.querySelector('main input'), output=document.querySelector('section');
const button=document.querySelector('button');
input.addEventListener('input',()=>{
  button.setAttribute('aria-disabled','true');
  button.setAttribute('aria-invalid','true');
  if(document.activeElement!==input)return;
  setTimeout(()=>{button.setAttribute('aria-disabled','false');button.setAttribute('aria-invalid','false');},15);
});
document.querySelector('button').onclick=()=>{
  if(button.getAttribute('aria-disabled')!=='false'||document.activeElement!==button){
    input.value='';output.textContent='Please provide valid search criteria to perform a search.';return;
  }
  input.disabled=true;output.replaceChildren();
  setTimeout(()=>{
    input.disabled=false;
    if(input.value==='Registered Control'){
      output.innerHTML='<div role=status>Results: 1</div><table><tr class="div-table-row"><td><button><span class=cell>Registered Control</span></button></td><td>0000123456</td><td>Active</td></tr></table>';
      output.querySelector('button').onclick=()=>{
        output.querySelector('tr').classList.add('selected');
        const aside=document.createElement('aside');aside.setAttribute('role','complementary');
        aside.innerHTML='<h4>Registered Control</h4><table><tr class=detail><td>Status</td><td>Active</td></tr></table>';
        output.append(aside);
      };
    }else{const h=document.createElement('h3');h.textContent='No results were found for "'+input.value+'"';output.append(h);}
  },10);
};
</script></main>"""

class SourceForm(unittest.TestCase):
    def test_script_in_chromium(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            try:
                page=browser.new_page()
                page.route("**/*",lambda route:route.fulfill(body=HTML,content_type="text/html"))
                page.goto(SOURCE)
                page.evaluate("""() => {window.chrome={runtime:{id:'local',onMessage:{addListener(f){window.collect=f}}}}}""")
                page.add_script_tag(path=str(Path(__file__).resolve().parents[1]/'deployment/staging_connector/registry-nd.js'))
                def send(operation,name,identifier=None):
                    q=dict(state="ND",operation=operation,name=name)
                    if identifier:q['identifier']=identifier
                    return page.evaluate("""q=>new Promise(done=>collect({action:'registry-nd',query:q,budgetMs:500},{id:'local'},done))""",q)
                empty=send("search","Men's Bible Study of Tampa Bay, Inc")
                self.assertEqual(empty['evidence']['rows'],[])
                found=send("search","Registered Control")
                self.assertEqual(found['evidence']['rows'][0]['identifier'],'0000123456')
                detail=send("detail","Registered Control","0000123456")
                self.assertEqual(detail['evidence']['fields']['Status'],'Active')
                self.assertFalse(send("detail","Different Organization","0000123456")['ok'])
                # The worker verifies the actual request filters before it
                # attaches them to evidence. The DOM cannot attest to them.
                self.assertNotIn('contains',empty['evidence'])
                self.assertNotIn('active_only',empty['evidence'])
            finally:
                browser.close()
