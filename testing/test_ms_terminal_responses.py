"""Exercise the staging collector on an isolated registry-shaped Chromium page."""
import time
from pathlib import Path
from unittest import TestCase
from playwright.sync_api import sync_playwright
from testing.run_ms_reuse_guardrails import URL, HTML


class MississippiResponses(TestCase):
    def test_confirmed_http_error_and_empty_detail(self):
        source = Path(__file__).resolve().parents[1] / "deployment/staging_connector"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page()
            page.route("**/*", lambda route: route.fulfill(body=HTML, content_type="text/html")
                       if route.request.url == URL else route.fulfill(status=503, body="Unavailable")
                       if "ExecuteSearch" in route.request.url else route.fulfill(status=200,body=""))
            page.add_init_script("""window.chrome={runtime:{id:'fixture',onMessage:{addListener(f){window.listener=f}}}};
              window.command=(q,reuse)=>new Promise(resolve=>listener({action:'registry-ms',query:q,
                requireFreshGrid:reuse,budgetMs:5000},{id:'fixture'},resolve));""")
            page.goto(URL)
            for file in ("registry-ms-main.js", "registry-content.js"):
                page.add_script_tag(content=(source/file).read_text(encoding="utf-8"))
            search = {"state":"MS","operation":"search","name":"Mercy Corps"}
            self.assertTrue(page.evaluate("q=>command(q,false)", search)["ok"])
            page.evaluate("""() => {
              document.getElementById('printDiv1').remove();
              document.querySelector('#kendoSearchResults').onclick=()=>{
                const modal=document.createElement('div');modal.id='modalwindow';modal.style.height='32px';
                document.body.appendChild(modal);
                const req=new XMLHttpRequest();
                req.open('GET','~/ViewXSLTFileByName.aspx?providerName=CH_EntityBasedFilingDetails&FilingId=123');
                req.send();
              };
              document.querySelector('#SearchButton').onclick=()=>{
                const req=new XMLHttpRequest();req.open('POST','/Services/Common/IFSServices.asmx/ExecuteSearch');
                req.send(JSON.stringify({entityName:'Error test'}));
              };
            }""")
            detail=page.evaluate("q=>command(q,false)",{"state":"MS","operation":"detail","identifier":"100000143"})
            self.assertFalse(detail["ok"])
            self.assertEqual(detail["reason"],"NY_CONNECTOR_MS_DETAIL_UNAVAILABLE")
            start=time.monotonic()
            failed=page.evaluate("q=>command(q,true)",{**search,"name":"Error test"})
            self.assertLess(time.monotonic()-start,3)
            self.assertEqual(failed["reason"],"NY_CONNECTOR_MS_SEARCH_UNAVAILABLE")
            self.assertEqual(failed["ms_diagnostic"]["http_status"],503)
            self.assertNotIn("evidence",failed)
