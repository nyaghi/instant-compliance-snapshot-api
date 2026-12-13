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

    def test_partial_retry_requires_a_new_confirmed_response(self):
        import json
        source = Path(__file__).resolve().parents[1] / "deployment/staging_connector"
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page()
            statuses = iter([403, 200])
            requests = []
            def serve(route):
                if "ExecuteSearch" in route.request.url:
                    requests.append(route.request.post_data_json["entityName"])
                    status = next(statuses)
                    route.fulfill(status=status, content_type="application/json",
                                  body=json.dumps({"d":json.dumps("")}) if status == 200 else "Forbidden")
                else:
                    route.fulfill(body=HTML, content_type="text/html")
            page.route("**/*", serve)
            page.add_init_script("""window.chrome={runtime:{id:'fixture',onMessage:{addListener(f){window.listener=f}}}};
              window.command=(name,confirmed,budget)=>new Promise(resolve=>listener({action:'registry-ms',
                query:{state:'MS',operation:'search',name}, requireFreshGrid:true,
                requireConfirmedResponse:confirmed,budgetMs:budget},{id:'fixture'},resolve));""")
            page.goto(URL)
            for file in ("registry-ms-main.js","registry-content.js"):
                page.add_script_tag(content=(source/file).read_text(encoding="utf-8"))
            page.evaluate("""() => {
              const grid=document.querySelector('#kendoSearchResults');
              grid.style.display='block';
              document.querySelector('#SearchButton').onclick=()=>{
                const x=new XMLHttpRequest();
                x.open('POST','/Services/Common/IFSServices.asmx/ExecuteSearch');
                x.send(JSON.stringify({entityName:document.querySelector('input').value}));
              };
            }""")
            name="BEVERLY HOSPITAL ADDISON"
            first=page.evaluate("n=>command(n,false,2000)",name)
            self.assertEqual(first['ms_diagnostic']['http_status'],403)
            self.assertFalse(first['ok'])
            retry=page.evaluate("n=>command(n,true,3000)",name)
            self.assertTrue(retry['ok'],retry)
            self.assertEqual(retry['evidence']['total'],0)
            self.assertEqual(requests,[name,name])
            page.evaluate("""() => {document.querySelector('#SearchButton').onclick=()=>{
              document.querySelector('.k-pager-info').textContent='No Matches Found.';
            }}""")
            stale=page.evaluate("n=>command(n,true,700)",name)
            self.assertFalse(stale['ok'])
            self.assertNotIn('evidence',stale)
