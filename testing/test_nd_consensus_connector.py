"""Exercise signed North Dakota follow-ups and their actual source-page archive."""
import base64
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw
from pypdf import PdfReader
from deployment import nd_consensus_evidence as nd
from deployment import state_snapshots as snapshots
import registry_snapshot_server as master


class ConsensusEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = snapshots.SQLiteStore(Path(self.tmp.name) / "snapshots.db")
        stack = patch.object(snapshots, "STORE", self.store)
        stack.start()
        self.addCleanup(stack.stop)
        self.master = SimpleNamespace(ny_connector_pack=lambda r: "test-token", final_four_connector_failure=lambda *a, **k: {"status":"Review Required"})
        self.ids = ["0004011262", "0005917531"]
        self.frames = []
        for color in ["yellow", "blue"]:
            data = io.BytesIO()
            image = Image.new("RGB", (620, 420), color)
            ImageDraw.Draw(image).rectangle((15, 20, 505, 90), fill="black")
            image.save(data, "PNG")
            self.frames.append(base64.b64encode(data.getvalue()).decode())

    def begin(self, name, ein):
        self.rows = [dict(identifier=i, name=title, raw_status="Inactive - Involuntary") for i, title in zip(self.ids, [name.upper(), name])]
        self.record = dict(state="ND", organization_name=name, ein=ein, issued=time.time(), expires=time.time()+30,
            completed=[dict(query=dict(state="ND", operation="search",name=name), evidence=dict(complete=True, total=2, rows=self.rows))])
        self.result = dict(ein=ein, state="ND", status="Closed / Withdrawn / Canceled", status_reason="ND_MATCHING_RECORDS_INACTIVE",
            matched_registry_identifier=", ".join(self.ids), matched_registry_name=name.upper(), evidence_url="")
        return nd.prepare_details(self.master,self.record,self.result)

    def advance(self, command, index, status="Inactive - Involuntary", capture=True):
        query = command["query"]
        evidence = dict(query=query, complete=True, name=query["name"], identifier=query["identifier"], fields={"Status":status}, source_url=nd.URL)
        payload=dict(query_id=command["query_id"],evidence=evidence)
        if capture:
            payload["state_snapshot"]=dict(query=query, captured_at=time.time(),source_url=nd.URL,
                public_text=query["name"]+" "+query["identifier"]+" "+status,image=self.frames[index])
        code, response=nd.finish_detail(self.master,self.record,payload,"advance")
        self.assertEqual(code,200)
        return response

    def test_both_originals_and_pdf(self):
        roster = json.loads(Path(os.environ["CC_CONTROL150"]).read_text("utf-8-sig")) if os.environ.get("CC_CONTROL150") else [{"name":"The American Tinnitus Association","ein":"93-0749558"}]
        for org in roster:
            with self.subTest(ein=org["ein"]):
                first=self.begin(org["name"],org["ein"])
                second=self.advance(first,0)
                self.assertEqual(second["query"]["identifier"],self.ids[1])
                result=self.advance(second,1)["result"]
                key=result["evidence_url"].split("/")[-1][:-4]
                meta,raw,_=self.store.load(key)
                self.assertEqual(json.loads(raw),self.frames)
                self.assertEqual(meta["ein"],snapshots.digits(org["ein"]))
                self.assertEqual(len(PdfReader(io.BytesIO(snapshots.render_pdf(meta,raw))).pages),2)

    def test_signed_route_completes_both_evidence_commands(self):
        name, ein = "American Tinnitus Association", "93-0749558"
        host = "https://staging.example.test"
        auth = dict(email="example@example.test", admin_passcode="fixture", device_id="fixture-device-test")
        def send(action, **data):
            code, response = master.final_four_connector_request(dict(auth, action=action, **data), host)
            self.assertEqual(code, 200, response.get("error"))
            return response
        with patch.object(master,"trial_identity",return_value={"origin":host,"permanent_staging":True}), \
             patch.object(master,"NY_CONNECTOR_SIGNING_KEY","k"*40), patch.object(master,"is_verified_internal_passcode",return_value=True):
            reply = send("start",state="ND",organization_name=name,ein=ein)
            q = reply["query"]
            rows = [dict(identifier=n,name=title,raw_status="Inactive - Involuntary") for n,title in zip(self.ids,[name.upper(), name])]
            evidence = dict(query=q, source_url=nd.URL, complete=True, term=q["name"], contains=True, active_only=False,total=2,rows=rows)
            reply = send("advance", check_token=reply["check_token"], query_id=reply["query_id"], evidence=evidence)
            for index, ident in enumerate(self.ids):
                self.assertEqual(reply["phase"],"search",reply.get("result",{}).get("comments"))
                q = reply["query"]
                self.assertEqual(q["identifier"],ident)
                evidence = dict(query=q,source_url=nd.URL,complete=True,name=q["name"],identifier=ident,fields={"Status":"Inactive - Involuntary"})
                image = dict(query=q,source_url=nd.URL,captured_at=time.time(),public_text=q["name"]+" "+ident,image=self.frames[index])
                reply = send("advance", check_token=reply["check_token"],query_id=reply["query_id"],evidence=evidence,state_snapshot=image)
            self.assertEqual(reply["result"]["status"],"Closed / Withdrawn / Canceled")
            self.assertTrue(reply["result"]["evidence_url"].startswith("/state-snapshots/"))

    def test_optional_failure_preserves_status_and_does_not_attach_partial_evidence(self):
        first=self.begin("American Tinnitus Association","93-0749558")
        self.assertEqual(nd.finish_detail(self.master,self.record,{"query_id":"stale"},"fail")[0],409)
        second=self.advance(first,0)
        self.assertEqual(nd.finish_detail(self.master,self.record,{"query_id":second["query_id"]},"fail")[1]["result"],self.result)
        self.assertEqual(self.advance(second,1,capture=False)["result"],self.result)

    def test_conflicting_detail_requires_review(self):
        first=self.begin("American Tinnitus Association","93-0749558")
        self.assertEqual(self.advance(first,0,status="Active")["result"]["status"],"Review Required")

    def test_other_account_and_other_run_are_excluded(self):
        first=self.begin("American Tinnitus Association","93-0749558")
        second=self.advance(first,0)
        self.advance(second,1)
        for record,result in [({**self.record,"source_archive_run_id":"wrong-run-0123456"},self.result),
                               (self.record,{**self.result,"ein":"99-0000000"})]:
            self.assertFalse(nd.attach_details(record,result)["evidence_url"])

    def test_michigan_exhausted_transport_keeps_one_postrun_recovery(self):
        roster=json.loads(Path(os.environ["CC_CONTROL150"]).read_text("utf-8-sig")) if os.environ.get("CC_CONTROL150") else [{"name":"1921 Institute","ein":"88-1204722"}]
        for org in roster:
            row=dict(status="Unable to Verify",success=False,reason_code="MI_EIN_TRANSPORT_TIMEOUT",
                     source_attempts=["Michigan EIN attempt 1: timed out","Michigan EIN attempt 2: Michigan EIN recovery budget exhausted"])
            with patch.object(master,"run_state_lookup",return_value=row.copy()) as lookup:
                result=master.run_single_state_lookup_reliably(org["name"],org["ein"],"MI")
                self.assertEqual(lookup.call_count,1)
                self.assertEqual(result["status"],row["status"])
