"""Run the three extension components together in an isolated Chromium profile."""
import html
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from playwright.sync_api import sync_playwright


class VerifiedTabHandoff(unittest.TestCase):
    def test_only_the_selected_public_filing_is_read(self):
        root = Path(__file__).resolve().parents[1] / "browser-connector"
        manifest = json.loads((root/"manifest.json").read_text(encoding="utf-8-sig"))
        scripts = [s for s in manifest["content_scripts"] if any(f.startswith("ok-") for f in s["js"])]
        host = "https://charityclarity-final-four-29-2.onrender.com"
        official = "https://business.sos.ok.gov/corp/charityDetail.aspx?id=4313036918"
        source = """<div id="charityDetailCard" style="width:650px;height:300px"><div class="entity-info-grid">
        <div class="entity-label">Filing Number:</div><div class="entity-value">4313036918</div>
        <div class="entity-label">Entity Name:</div><div class="entity-value">NORTHEAST HOSPITAL CORPORATION</div>
        <div class="entity-label">Status:</div><div class="entity-value">Expired</div></div>
        <table id="test_grdFilingList"><tr><th>View PDF</th><th>Document Number</th><th>Filing Type</th><th>Filing Date</th><th>Page Count</th></tr>
        <tr><td><a onclick='window.open("../CharityDocs/58523820002.pdf"); return false;'>Open PDF</a></td>
        <td>58523820002</td><td>Renewal Registration</td><td>February 14, 2023</td><td>4</td></tr></table></div>"""
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            extension = Path(folder)/"extension"; extension.mkdir()
            for filename in ("ok-recovery-bridge.js", "ok-verified-detail.js", "ok-recovery-worker.js", "ok-search-page.js"):
                shutil.copy(root/filename, extension/filename)
            (extension/"manifest.json").write_text(json.dumps(dict(manifest_version=3, name="OK test", version="1.0",
                    permissions=["debugger"], host_permissions=[host+"/*", "https://business.sos.ok.gov/corp/charityDetail.aspx*"],
                    background={"service_worker":"ok-recovery-worker.js"}, content_scripts=scripts)))
            context = pw.chromium.launch_persistent_context(str(Path(folder)/"profile"), channel="chromium", headless=True,
                    args=[f"--disable-extensions-except={extension}",f"--load-extension={extension}"])
            try:
                context.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8",body=source if r.request.url==official else "<main>Staging fixture</main>"))
                source_tab = context.new_page(); source_tab.goto(official)
                page = context.new_page(); page.goto(host)
                page.wait_for_function("document.documentElement.dataset.ccOkVerifiedFiling==='1'")
                def request(name):
                    return page.evaluate("""name => new Promise((resolve,reject)=>{
                      const timer=setTimeout(()=>reject(Error('No connector reply')),9000);
                      const receive=e=>{if(e.data?.channel==='cc-ok-verified-response'){
                        removeEventListener('message',receive); clearTimeout(timer); resolve(e.data.response);}};
                      addEventListener('message',receive);postMessage({channel:'cc-ok-verified-request',
                        id:'case',name,identifier:'4313036918'},location.origin);})""", name)
                response = request("Northeast Hospital Corporation")
                self.assertIn("result",response,response)
                self.assertEqual(response["result"]["rows"][0]["document"],"58523820002")
                self.assertGreater(len(response["result"]["image"]),500)
                wrapped = source.replace('<table id="test_grdFilingList">', '<div id="test_grdFilingList"><table>').replace('</table>', '</table></div>')
                source_tab.set_content(wrapped)
                response = request("Northeast Hospital Corporation")
                self.assertIn("result", response, response)
                self.assertEqual(response["result"]["rows"][0]["document"], "58523820002")
                self.assertGreater(len(response["result"]["image"]), 500)
                self.assertIn("error",request("Different Hospital"))
                roster = os.environ.get("CC_OK_TEST_ROSTER")
                if roster:
                    cases = json.loads(Path(roster).read_text(encoding="utf-8-sig"))
                    self.assertEqual(len(cases), len({case["ein"] for case in cases}))
                    for case in cases:
                        with self.subTest(ein=case["ein"]):
                            source_tab.set_content(wrapped.replace("NORTHEAST HOSPITAL CORPORATION", html.escape(case["name"])))
                            result = request(case["name"])
                            self.assertIn("result", result, result)
                            self.assertEqual(result["result"]["rows"][0]["document"], "58523820002")
                            self.assertGreater(len(result["result"]["image"]), 500)
                for invalid in (wrapped.replace('</table>', '</table><table></table>'),
                                wrapped.replace('Filing Date', 'Effective Date'),
                                wrapped.replace('</table>', '</table><a aria-label="Next page">Next</a>')):
                    source_tab.set_content(invalid)
                    self.assertIn("error", request("Northeast Hospital Corporation"))
                source_tab.set_content("<p>Security Verification</p>")
                self.assertIn("error",request("Northeast Hospital Corporation"))
            finally:
                context.close()
