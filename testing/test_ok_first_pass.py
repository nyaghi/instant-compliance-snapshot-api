"""Exercise Oklahoma on the actual extension message path with registry fixtures."""
import html
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "browser-connector"
SITE = "https://charityclarity-final-four-29-2.onrender.com"
STATE = "https://business.sos.ok.gov"
FORM = STATE + "/corp/charityInquiryFind.aspx"
DETAIL = STATE + "/corp/charityDetail.aspx?id=4313036918"


class OklahomaFirstPass(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        ext = Path(tmp.name) / "connector"
        ext.mkdir()
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8-sig"))
        scripts = [s for s in manifest["content_scripts"] if any(f.startswith("ok-") for f in s["js"])]
        for file in ROOT.glob("ok-*.js"):
            staged = ROOT.parent / "deployment" / "staging_connector" / file.name
            shutil.copy(staged if staged.exists() else file, ext / file.name)
        for filename in ("ok-source-setup.html", "ok-source-setup.js", "owned-source-pixels.js"):
            shutil.copy(ROOT.parent / "deployment" / "staging_connector" / filename, ext / filename)
        # Chromium may start an extension-created tab's first request before
        # Playwright attaches its fixture routes. Admit the blank QA target
        # first. DNS mapping below also prevents a missed route reaching a registry.
        (ext/"main.js").write_text("""
          const createTestTab = chrome.tabs.create.bind(chrome.tabs);
          chrome.tabs.create = async options => {
            const tab = await createTestTab({...options, url:'about:blank'});
            await new Promise(resolve => setTimeout(resolve, 250));
            return chrome.tabs.update(tab.id, {url:options.url});
          };
          importScripts('owned-source-pixels.js','ok-recovery-worker.js','ok-first-pass-worker.js');""")
        (ext/"manifest.json").write_text(json.dumps(dict(manifest_version=3,name="OK QA",version="1.0",
            permissions=["storage","debugger"],host_permissions=[SITE+"/*",STATE+"/*"],
            content_scripts=scripts,background={"service_worker":"main.js"})))
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.ctx = pw.chromium.launch_persistent_context(str(Path(tmp.name)/"profile"), channel="chromium",headless=True,
            args=["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-extensions-except="+str(ext),"--load-extension="+str(ext)])
        self.addCleanup(self.ctx.close)
        self.ctx.route(SITE+"/**", lambda r:r.fulfill(content_type="text/html; charset=utf-8",body="<main>Oklahoma connector QA</main>"))
        self.page = self.ctx.new_page()
        self.page.goto(SITE)
        self.page.wait_for_function("document.documentElement.dataset.ccOkFirstPass==='1'")
        self.posts = []
        self.mode = "exact"
        self.name = "Northeast Hospital Corporation"

    def fixture(self,route):
        req = route.request
        if req.url == DETAIL:
            body = f'''<div id="charityDetailCard" style="width:650px;height:300px"><div class="entity-info-grid">
            <label class="entity-label">Entity Name:</label><b class="entity-value">{html.escape(self.name)}</b>
            <label class="entity-label">Status:</label><b class="entity-value">Expired</b>
            <label class="entity-label">Entity Address:</label><b class="entity-value">123 Main St, Boston, MA 02108</b>
            <label class="entity-label">Registered Agent Address:</label><b class="entity-value">456 Other St</b>
            <label class="entity-label">Filing Number:</label><b class="entity-value">4313036918</b></div>
            <div id="a_grdFilingList"><table><tr><th>View PDF</th><th>Document Number</th><th>Filing Type</th>
            <th>Filing Date</th><th>Page Count</th></tr><tr><td><a onclick='window.open("../CharityDocs/58523820002.pdf"); return false;'>View</a></td>
            <td>58523820002</td><td>Renewal Registration</td><td>February 14, 2023</td><td>4</td></tr></table></div></div>'''
            if self.mode == "slow-filing":
                body = ('<p>Please complete the verification below to view entity detail.</p>'
                        '<template id="released">' + body + '</template>'
                        '<script>setTimeout(()=>document.querySelector("main").replaceChildren('
                        'document.querySelector("#released").content.cloneNode(true)),19500)</script>')
        elif req.url != FORM:
            return route.abort()
        elif req.method == "POST" and "singlename=" in (req.post_data or ""):
            self.posts.append(req.post_data)
            if self.mode == "verify":
                body = "<p>Please wait for security verification to complete and try again.</p>"
            elif self.mode in ("recover", "cleared", "edited", "reset-name") and len(self.posts) == 1:
                body = ('<p>Please wait for security verification to complete and try again.</p>'
                        '<form method="post"><input name="singlename" value="'+html.escape(self.name,quote=True)+'">'
                        '<input type="submit" id="q_SearchNameButton" value="Search"></form>')
                if self.mode in ("cleared", "edited", "reset-name"):
                    edit = "document.querySelector('input').value='Another organization';" if self.mode == "edited" else ""
                    if self.mode == "reset-name":
                        edit = "document.querySelector('input').value='';"
                    body += "<script>setTimeout(()=>{document.querySelector('p').remove();" + edit + "},1000)</script>"
            elif self.mode in ("empty","later-refusals"):
                # The recorded registry result page exposes this native Cancel
                # submit to return to the name form. A bare paragraph cannot
                # exercise a subsequent term under the current source contract.
                body = ('<p>No records found.</p><form method="post">'
                        '<input id="ctl00_DefaultContent_CharityNameSearch1_Button9" '
                        'name="ctl00$DefaultContent$CharityNameSearch1$Button9" '
                        'type="submit" value="Cancel"></form>')
            else:
                body = f'<table id="x_EntityGridView"><tr><td><a href="{DETAIL}">4313036918</a></td><td>{html.escape(self.name)}</td></tr></table>'
                if self.mode == "slow-filing":
                    body = ('<template id="results">' + body + '</template>'
                            '<script>setTimeout(()=>document.querySelector("main").replaceChildren('
                            'document.querySelector("#results").content.cloneNode(true)),16000)</script>')
                if self.mode=="duplicate":body=body.replace("</table>",body[body.index("<tr>"):body.index("</table>")]+"</table>")
                if self.mode=="paged":body+='<a href="#Page$2">2</a>'
        elif req.method == "POST":
            body = '<form method="post"><input name="singlename"><input type="submit" id="q_SearchNameButton" value="Search"></form>'
            if self.mode in ("brief-refusal","cancel-only","short-notice-only","later-refusals"):
                body += """<p id="notice"></p><script>
                  document.querySelector('form').addEventListener('submit',event=>{
                    if(window.testClicked || (MODE==='later-refusals' && document.querySelector('[name=singlename]').value==='First published alias'))return;
                    window.testClicked=true;
                    if(MODE!=='short-notice-only')event.preventDefault();
                    if(MODE!=='cancel-only') {
                      setTimeout(()=>document.querySelector('#notice').textContent='Please wait for security verification to complete and try again.',35);
                      setTimeout(()=>document.querySelector('#notice').textContent='',55);
                    }
                  });
                  </script>""".replace("MODE",repr(self.mode))
            if self.mode == "button-delayed":
                body = body.replace('id="q_SearchNameButton"', 'disabled id="q_SearchNameButton"')
                body += '<script>setTimeout(()=>document.querySelector("input[type=submit]").disabled=false,1000)</script>'
        else:
            body = '<form method="post"><label><input type="radio" id="q_RadioButtonList1_0" name="kind" value="name" required>Search by Name</label><input id="q_buttonOk" type="submit" value="Search"></form>'
        route.fulfill(content_type="text/html; charset=utf-8",body="<main>"+body+"</main>")

    def request(self, command="start", request_id=None,terms=None, **extra):
        import uuid
        ident = request_id or str(uuid.uuid4())
        msg = dict(channel="cc-ok-first-request",command=command,id=ident,callId=str(uuid.uuid4()),name=self.name,terms=terms or [self.name], **extra)
        result = self.page.evaluate("""msg=>new Promise((resolve,reject)=>{
          const timer=setTimeout(()=>reject(Error('No extension response')),60000);
          const done=e=>{if(e.source===window && e.data?.channel==='cc-ok-first-response' && e.data.callId===msg.callId){
            clearTimeout(timer);removeEventListener('message',done);resolve(e.data.response);}};
          addEventListener('message',done);postMessage(msg,location.origin);})""",msg)
        return ident,result

    def test_selected_detail_transfers_only_the_original_linked_pdf(self):
        import uuid
        from deployment import ok_verified_filing as ok
        from unittest.mock import patch
        self.ctx.route(STATE+"/**", self.fixture)
        url = STATE + "/CharityDocs/58523820002.pdf"
        raw = b"%PDF-1.4" + bytes(range(256)) * 8500
        hits = []
        def document(route):
            hits.append(route.request.url)
            route.fulfill(content_type="application/pdf", body=raw)
        self.ctx.route(url, document)
        worker = self.ctx.service_workers[0]
        key = worker.evaluate("okSourceEnrollmentKey()")
        setup = self.ctx.new_page()
        setup.goto(worker.url.rsplit("/", 1)[0] + "/ok-source-setup.html")
        setup.wait_for_function("document.querySelector('#public-key').textContent.length === 88")
        self.assertEqual(setup.locator("#public-key").inner_text(), key)
        setup.close()
        self.assertFalse(worker.evaluate("okSourceKeyPair().then(p=>p.privateKey.extractable)"))
        run = str(uuid.uuid4())
        args = dict(filing="4313036918", sourceRun=run, ein="123456789")
        with patch.dict(os.environ, {"CC_OK_SOURCE_PUBLIC_KEYS":key}):
            _, result = self.request("selected-detail", **args, sourceKeys=[key])
            self.assertEqual(result.get("phase"), "detail", result)
            detail = result["detail"]
            self.assertEqual(ok.verified_original(detail, {"id":run,"ein":args["ein"]}, "58523820002"), raw)
            _, no_key = self.request("selected-detail", **args, sourceKeys=["different"])
            self.assertNotIn("source_originals", no_key["detail"])
            self.assertEqual(hits, [url])
            self.ctx.route(url, lambda route: route.fulfill(status=403, body="Unavailable"))
            _, denied = self.request("selected-detail", **args, sourceKeys=[key])
            self.assertEqual(denied.get("phase"), "detail", denied.get("error"))
            self.assertNotIn("source_originals", denied["detail"])

    def test_slow_search_and_naturally_released_filing(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode = "slow-filing"
        _,out = self.request()
        self.assertEqual(out.get("phase"), "detail", out.get("error"))
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(out["detail"]["identifier"], "4313036918")
        self.assertGreater(len(out["detail"]["image"]), 500)

    def test_waits_for_enabled_ordinary_search_button(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="button-delayed"
        _,out=self.request()
        self.assertEqual(out.get("phase"),"detail",out.get("error"))
        self.assertEqual(len(self.posts),1)

    def test_persistent_rejection_prevents_second_submission(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="recover"
        _,out=self.request()
        self.assertEqual(out.get("phase"),"source-unavailable",out.get("error"))
        self.assertEqual(len(self.posts),1)
        self.assertNotIn("detail",out)

    def test_first_pass_and_guardrails(self):
        self.ctx.route(STATE+"/**", self.fixture)
        for mode,expected in [("exact","detail"),("empty","complete"),("paged","detail"),("duplicate","competing-filings"),("verify","source-unavailable")]:
            self.mode=mode
            count=len(self.posts)
            ident,out=self.request()
            self.assertEqual(out.get("phase"),expected,out)
            self.assertEqual(len(self.posts),count+1)
            if mode=="exact":
                self.assertEqual(out["detail"]["address"],"123 Main St, Boston, MA 02108")
                self.assertEqual(out["detail"]["rows"][0]["document"],"58523820002")
                self.assertGreater(len(out["detail"]["image"]),500)
            if mode=="duplicate":
                self.assertNotIn("detail",out)
                self.assertEqual(len(out['receipts'][0]['rows']),2)
            if mode=="verify":self.assertNotIn("requestId",out)
        roster=os.getenv("CC_OK_TEST_ROSTER")
        if roster:
            cases=json.loads(Path(roster).read_text(encoding="utf-8-sig"))
            self.assertEqual(len({c["ein"] for c in cases}),len(cases))
            self.mode="exact"
            for case in cases:
                with self.subTest(ein=case["ein"]):
                    self.name=case["name"]
                    _,out=self.request()
                    self.assertEqual(out.get("phase"),"detail",out)
                    self.assertEqual(out["detail"]["name"],self.name)

    def test_short_refusal_rearms_one_ordinary_click(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="brief-refusal"
        _,result=self.request()
        self.assertEqual(result.get("phase"),"detail",result)
        self.assertEqual(len(self.posts),1)
        self.assertEqual(result["firstSearch"]["clicks"],2)
        self.assertIn("clickEvent",result["firstSearch"])
        self.assertIn("retryClickEvent",result["firstSearch"])
        self.assertGreaterEqual(result["firstSearch"]["retried"],result["firstSearch"]["cleared"])

    def test_each_later_term_recovers_only_its_own_refused_action(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="later-refusals"
        terms=["First published alias","Second published alias","Third published alias"]
        _,out=self.request(terms=terms)
        self.assertEqual(out.get("phase"),"complete",out)
        self.assertEqual([r["term"] for r in out["receipts"]],terms)
        self.assertEqual(len(self.posts),3)
        self.assertEqual([t["clicks"] for t in out["firstSearch"]["following"]],[2,2])

    def test_cancelled_form_without_registry_refusal_does_not_repeat(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="cancel-only"
        _,result=self.request()
        self.assertEqual(result.get("phase"),"form-no-result",result)
        self.assertEqual(result["firstSearch"]["clicks"],1)
        self.assertEqual(len(self.posts),0)
        self.assertNotIn("retryClickEvent",result["firstSearch"])

    def test_accepted_form_is_not_sent_twice(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="short-notice-only"
        _,result=self.request()
        self.assertEqual(result.get("phase"),"detail",result)
        self.assertEqual(result["firstSearch"]["clicks"],1)
        self.assertEqual(len(self.posts),1)

    def test_first_search_trace_tracks_dom_and_worker_read(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="slow-filing"
        _,out=self.request()
        self.assertEqual(out.get("phase"),"detail",out.get("error"))
        timing=out["firstSearch"]
        self.assertLessEqual(timing["clicked"],timing["visible"])
        self.assertLessEqual(timing["visible"],timing["read"])
        self.assertEqual(timing["lastPhase"],"rows")
        self.assertEqual(len(self.posts),1)

    def test_accepted_post_notice_clear_preserves_original_search(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode="edited"
        _,out=self.request()
        self.assertIn("original search", out.get("error", ""))
        self.assertEqual(len(self.posts),1)
        roster=os.getenv("CC_OK_TEST_ROSTER")
        cases=json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [{"name":self.name}]
        for case in cases:
            with self.subTest(name=case["name"]):
                self.mode="cleared"
                self.name=case["name"]
                self.posts.clear()
                _,out=self.request()
                # This fixture accepted a real POST; it did not cancel the
                # native submission. Clearing its notice is not a new search.
                self.assertEqual(out.get("phase"),"form-no-result",out.get("error"))
                self.assertEqual(len(self.posts),1)
                self.assertNotIn('detail',out)
                self.assertGreater(out['firstSearch']['postNavigation'],0)

    def test_accepted_post_reset_form_does_not_authorize_another_search(self):
        self.ctx.route(STATE+"/**", self.fixture)
        self.mode = "reset-name"
        _, out = self.request()
        self.assertEqual(out.get("phase"), "form-no-result", out.get("error"))
        self.assertEqual(len(self.posts), 1)
        self.assertNotIn('detail',out)
        self.assertGreater(out['firstSearch']['postNavigation'],0)
