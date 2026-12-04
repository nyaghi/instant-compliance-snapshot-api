"""Offline browser and workflow replays. State pages are modeled locally."""
import json
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from deployment import staging_workflows
import registry_snapshot_server as cc
from testing.test_selected_initialization_browser import replay, sync_playwright

QA = Path(os.environ["CC_CONTROL_QA"]) if os.environ.get("CC_CONTROL_QA") else None
ROSTER = json.loads((QA / "controls-100.json").read_bytes()) if QA else [
    {"name": "Local fixture", "ein": "12-3456789"}]
CONTENT = (Path(__file__).resolve().parents[1] / "deployment/staging_connector/registry-content.js").read_text(encoding="utf8")


class FirstPassRecovery(TestCase):
    def test_browser_recovery(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            # Only the final aria-current mutation signals the completed Tennessee grid.
            wait_fn = CONTENT[CONTENT.index("  function wait("):CONTENT.index("  function set(")]
            tn_parser = CONTENT[CONTENT.index("  function tnPage()"):CONTENT.index("  async function tnCloseDetail")]
            tn_html = """<div id="SearchResults_fixture"><div class="k-grid"><table role="grid"><thead><tr>"""
            columns = ["FileNumber","DisplayName","OtherNames","Status","City","StateName","RegistrationDate"]
            tn_html += "".join(f'<th data-field="{key}">{key}</th>' for key in columns)
            tn_html += '</tr></thead><tbody></tbody></table><b class="k-pager-info">No items to display</b><span>0</span>No Records Available</div></div>'
            fl_html = """<form method="post"><input name="ctl00$cpMainContent$BusinessNameTb">
                <input name="ctl00$cpMainContent$SingleSearchBt"><input name="__VIEWSTATE" value="current"></form>"""
            page.route("**/*", lambda route: route.fulfill(status=200,content_type="text/html", body=fl_html))
            for org in ROSTER:
                with self.subTest(org=org["name"]):
                    result = replay(browser,pw,"CA",org,widget=True)
                    self.assertEqual(result["fact"]["widget_shell_reload"]["count"],1)
                    self.assertEqual(result["fact"]["outcome"],"captured",result["fact"])
                    self.assertEqual(len(result["run"].documents),1)
                    page.goto(cc.FL_CHECK_A_CHARITY_URL)
                    page.locator("input").first.fill(org["name"])
                    self.assertTrue(cc.fl_completed_search_form_available(page,timeout_ms=250))
                    page.locator('[name="__VIEWSTATE"]').evaluate("e=>e.remove()")
                    self.assertFalse(cc.fl_completed_search_form_available(page,timeout_ms=250))
                    page.set_content(tn_html)
                    self.assertEqual(page.evaluate("""async name => {
                        const TN=true,NV=false,visible=e=>!!e,text=e=>e?.innerText.trim()||'';
                        const wfcAwait=(_id,fn)=>fn();
                        """ + wait_fn + tn_parser + """
                        const grid=document.querySelector('.k-grid');
                        const mask=document.createElement('div');mask.className='k-loading-mask';
                        const found=await tnChanged(()=>{
                          grid.append(mask);
                          setTimeout(()=>mask.remove(),5);
                          setTimeout(()=>grid.querySelector('span').setAttribute('aria-current','page'),20);
                        },Date.now()+1500,null,name);
                        return found.total;
                    }""",org["name"]),0)
            for options in ({"blocked": True},{"wrong_id":True},{"stays_pending":True}):
                result=replay(browser,pw,"CA",ROSTER[0],widget=True,**options)
                self.assertFalse(result["run"].documents)
                if "blocked" in options:self.assertNotIn("widget_shell_reload",result["fact"])
            browser.close()

    def test_fl_entry_timeout_after_form_arrived(self):
        for org in ROSTER:
            page=MagicMock()
            page.url=cc.FL_CHECK_A_CHARITY_URL
            page.goto.side_effect=TimeoutError("Timed out before the commit notification")
            page.locator.return_value.evaluate.return_value=True
            page.expect_navigation.return_value.__enter__.return_value.value=SimpleNamespace(status=200,url=page.url)
            page.evaluate.return_value=[{"text":f"{org['name']} License/Registration Number CH3543 Expiration Date 1/31/2027 Status Current EIN {org['ein']}","index":0}]
            transport=cc.FloridaVerifiedTransport(page)
            with patch.object(cc,"fl_verified_transport_first",return_value=False), patch.object(cc,"fl_business_lookup_enabled",return_value=False), \
                    patch.object(cc.checker,"find_visible_input",return_value=page), patch.object(cc,"readable_page_text",return_value=page.evaluate.return_value[0]["text"]), \
                    patch.object(cc,"registry_candidate_fields",return_value={"status":"Current"}), patch.object(cc.time,"sleep"):
                organization=SimpleNamespace(ein=org["ein"],organization_name=org["name"])
                result=cc.search_fl_with_transport(page,organization,transport,migration=MagicMock())
                self.assertTrue(page.get_by_role.return_value.click.called,(org["name"],result.source_note,result.error,page.goto.call_count))
                self.assertFalse(any(call.args[0]=="about:blank" for call in page.goto.call_args_list))
                page.goto.side_effect=None
                page.goto.return_value=SimpleNamespace(status=200,url=page.url)
                healthy=cc.search_fl_with_transport(page,organization,cc.FloridaVerifiedTransport(page),migration=MagicMock())
            for field in ("success","status","matched_registry_identifier","matched_registry_name"):
                self.assertEqual(getattr(result,field),getattr(healthy,field),(org["name"],field))

    def test_illinois_handoff(self):
        for org in ROSTER:
            ein=cc.canonical_ein_digits(org["ein"])
            record=dict(state="IL",organization_name=org["name"],ein=ein,purpose="identity",
                        pending={"query":{"ein":ein}},completed=[])
            row=cc.il_ga_connector_failure(record,"NY_CONNECTOR_IL_VERIFICATION_PENDING")
            self.assertIn(cc.format_ein(ein),row["identity"]["limitation"])
            self.assertFalse(row["identity"]["complete"])

    def test_same_workflow_ky_period(self):
        if not QA:self.skipTest("Requires the saved failing and recovered worker outputs")
        failed=json.loads((QA/"vp-period-57.json").read_bytes())
        recovered=json.loads((QA/"vp-period-62.json").read_bytes())["KY"]
        for org in ROSTER:
            ein=cc.canonical_ein_digits(org["ein"])
            ky={**failed["KY"],"organization_name":org["name"],"ein":ein}
            hi={**failed["HI"],"ein":ein,"tax_period_evidence":{**failed["HI"]["tax_period_evidence"],"ein":ein}}
            good=cc.reconcile_ky_workflow_period(ky,hi,ein)
            for key in ("status_reason","computed_due_date","renewal_filing_value","fiscal_year_end","raw_status_text"):
                self.assertEqual(good[key],recovered[key])
            self.assertEqual(good["evidence_url"],ky["evidence_url"])
            for changes in ({"ein":"wrong"},{"tax_year_label":2024},{"period_assumed":True},{"source_url":"https://example.org/"},{"period_begin":"2025-11-01"}):
                self.assertIs(cc.reconcile_ky_workflow_period(ky,{**hi,"tax_period_evidence":{**hi["tax_period_evidence"],**changes}},ein),ky)
            record=dict(ein=ein,states=["KY","HI"],mode="standard")
            kj=dict(state="KY",phase="done",result=ky)
            hj=dict(state="HI",phase="running")
            with patch.object(staging_workflows,"public_result",side_effect=lambda master,job,rec: job.get("result")):
                self.assertEqual(staging_workflows.poll_results(cc,[kj,hj],record,[]),[])
                self.assertEqual(staging_workflows.poll_results(cc,[kj,{**hj,"phase":"done","result":hi}],record,["HI"]),[good])
                self.assertEqual(staging_workflows.poll_results(cc,[kj,{**hj,"phase":"done","error":"TIMEOUT"}],record,[]),[ky])

