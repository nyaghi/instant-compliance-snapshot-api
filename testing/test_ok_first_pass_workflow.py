"""Exercise the normal optimized workflow against the Oklahoma staging route."""
import io
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from pypdf import PdfReader, PdfWriter

import registry_snapshot_server as master
from deployment import ok_verified_filing, state_snapshots
from deployment.performance_lab import final_four_asset
from testing import test_ok_first_pass as browser_fixture
from testing.test_ok_verified_filing import certificate


class LocalWorkflow(unittest.TestCase):
    def test_visible_record_and_issued_pdf_agree(self):
        t=browser_fixture.OklahomaFirstPass()
        self.addCleanup(t.doCleanups)
        t.setUp()
        site=browser_fixture.SITE
        t.ctx.route(browser_fixture.STATE+"/**",t.fixture)
        with tempfile.TemporaryDirectory() as tmp, patch.object(master, "trial_identity",return_value={"origin":site,"permanent_staging":True}), \
                patch.object(master,"NY_CONNECTOR_SIGNING_KEY","k"*40), patch.object(master,"is_verified_internal_passcode",return_value=True), \
                patch("deployment.performance_lab.trial_identity",return_value={"permanent_staging":True}):
            store=state_snapshots.SQLiteStore(Path(tmp)/"source.db")
            actions=[]
            def reply(route):
                packet=route.request.post_data_json
                actions.append(packet["action"])
                status,result=master.final_four_connector_request(packet,site)
                route.fulfill(status=status,content_type="application/json",body=json.dumps(result))
            t.ctx.route(site+"/api/final-four-connector",reply)
            t.page.goto(site+"/?collector_layout=duo&aurora_connector_test=background")
            t.page.wait_for_function("document.documentElement.dataset.ccOkFirstPass==='1'")
            source=(browser_fixture.ROOT.parent/"web-staging"/"optimized-workflows.js").read_text(encoding="utf-8")
            code=final_four_asset("optimized-workflows.js",source).replace("https://staging.compliance-express.com",site)
            t.page.add_script_tag(content=code)
            t.name="Unseen Local Test Organization"
            t.mode="slow-filing"
            writer=PdfWriter()
            writer.add_page(PdfReader(io.BytesIO(certificate(t.name))).pages[0])
            for _ in range(3):writer.add_blank_page(width=612,height=792)
            buffer=io.BytesIO()
            writer.write(buffer)
            source_url = browser_fixture.STATE + "/CharityDocs/58523820002.pdf"
            t.ctx.route(source_url, lambda route:route.fulfill(content_type="application/pdf",body=buffer.getvalue()))
            key = t.ctx.service_workers[0].evaluate("okSourceEnrollmentKey()")
            denied = Mock(side_effect=ok_verified_filing.CertificateUnavailable("HTTP 403"))
            original=ok_verified_filing.recover
            def resolve(master,scope,detail,**kwargs):
                return original(master,scope,detail,fetch=denied,store=store)
            with patch.dict(os.environ,{"CC_OK_SOURCE_PUBLIC_KEYS":key}), patch.object(ok_verified_filing,"recover",side_effect=resolve):
                rows=t.page.evaluate("""name=>CCOptimized.run({name,ein:'04-2121317',apiBase:location.origin,
                    states:['OK'],credentials:{email:'qa@example.com',device_id:'local-test-device',admin_passcode:'fixture'},
                    externalLookup:()=>{throw Error('Unexpected fallback.')}})""",t.name)
            denied.assert_not_called()
            self.assertEqual(actions,["ok-first-start","ok-first-finish"], [(row.get("reason_code"),row.get("comments")) for row in rows])
            self.assertEqual(rows[0]["matched_registry_identifier"],"4313036918")
            self.assertEqual(rows[0]["status"],"Delinquent")
            self.assertTrue(rows[0]["evidence_url"])
            t.mode="verify"
            blocked=t.page.evaluate("""name=>CCOptimized.run({name,ein:'04-2121317',apiBase:location.origin,
                states:['OK'],credentials:{email:'qa@example.com',device_id:'local-test-device',admin_passcode:'fixture'},
                externalLookup:()=>{throw Error('Unexpected fallback.')}})""",t.name)
            # Staging retains the attempted term in the existing partial-coverage result.
            self.assertEqual(blocked[0]["reason_code"],"OK_SEARCH_INCOMPLETE", blocked[0].get("comments"))
            self.assertEqual(blocked[0]["status"],"Site Not Reachable")
            self.assertFalse(blocked[0]["success"])
            self.assertNotIn("ok_first_pass",blocked[0])
            self.assertFalse(blocked[0].get("evidence_url"))
