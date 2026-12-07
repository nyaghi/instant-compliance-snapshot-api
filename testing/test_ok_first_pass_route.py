"""Guard the staged first-pass route, coverage checks, and negative evidence."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass, search_history, state_snapshots
from deployment.performance_lab import final_four_asset


def empty(term):
    return dict(term=term, phase="empty", rows=[], assisted=False, paged=False)


class FirstPassRoute(unittest.TestCase):
    def test_suffix_candidate_reuses_identity_guards(self):
        name="YWCA USA, Inc"
        identifier="4312591660"
        scope=dict(kind="ok-first-pass-v1",name=name,ein="131624103",terms=[name],alternate_names=["YWCA OF THE U.S.A. NATIONAL BOARD"])
        record=dict(id=identifier,name="YWCA USA")
        receipt=dict(term=name,phase="rows",paged=True,assisted=False,rows=[record,dict(id="4300600155",name="YWCA TULSA INC.")])
        packet=dict(phase="detail",receipts=[receipt],detail=dict(identifier=identifier,name="YWCA USA"))
        with patch("deployment.ok_verified_filing.recover",return_value={"verified":True}) as recover:
            self.assertTrue(ok_first_pass.finish(master,scope,packet)["verified"])
            self.assertEqual(recover.call_args.args[1]["verified_record_name"],"YWCA USA")
            for rival in ["YWCA USA INCORPORATED","YWCA OF THE U.S.A. NATIONAL BOARD"]:
                with self.assertRaises(ValueError):
                    ok_first_pass.finish(master,scope,dict(packet,receipts=[dict(receipt,rows=[record,dict(id="4300597359",name=rival)])]))
            with self.assertRaises(ValueError):
                ok_first_pass.finish(master,scope,dict(packet,detail=dict(identifier=identifier,name="YWCA TULSA INC.")))
            self.assertEqual(recover.call_count,1)

    def test_complete_empty_and_incomplete_searches(self):
        roster=os.environ.get("CC_OK_TEST_ROSTER")
        cases=json.loads(Path(roster).read_bytes()) if roster else [dict(name="Augustana College",ein="36-2167002")]
        with tempfile.TemporaryDirectory() as tmp, patch.object(master,"NY_CONNECTOR_SIGNING_KEY","k"*40):
            store=state_snapshots.SQLiteStore(Path(tmp)/"ok.db")
            for item in cases:
                with self.subTest(ein=item["ein"]):
                    start=ok_first_pass.start(master,dict(organization_name=item["name"],ein=item["ein"]),["qa","device-001"])
                    scope=master.identity_review_unpack(start["token"],"qa","device-001")
                    rows=[empty(t) for t in start["terms"]]
                    result=ok_first_pass.finish(master,scope,dict(phase="complete",receipts=rows),store=store)
                    self.assertEqual(result["status"],"Not Registered")
                    doc=search_history.loaded(result["search_history_url"].split("/")[2],store)[1]
                    self.assertEqual([r["query"]["name"] for r in doc["queries"]],start["terms"])
                    for override in (dict(paged=True),dict(assisted=True),dict(term="changed"),dict(phase="waiting"),
                                     dict(phase="rows",rows=[dict(name="Unrelated charity",id="1234")])):
                        with self.assertRaises(ValueError):
                            ok_first_pass.finish(master,scope,dict(phase="complete",receipts=[dict(rows[0],**override),*rows[1:]]),store=store)
                    with self.assertRaises(ValueError):
                        ok_first_pass.finish(master,scope,dict(phase="complete",receipts=rows[:-1]),store=store)
                    with self.assertRaises(ValueError):
                        master.identity_review_unpack(start["token"],"another","device-001")

    def test_exact_paged_match_still_requires_verified_certificate(self):
        from testing.test_ok_verified_filing import case, certificate
        from deployment.ok_verified_filing import recover
        from time import time
        name="Northeast Hospital Corporation"
        scope,detail=case(name,"04-2121317")
        scope.update(kind="ok-first-pass-v1", issued=time(), terms=[name], alternate_names=[])
        first=dict(term=name,phase="rows",paged=True,assisted=False,
                   rows=[dict(name=name,id=detail["identifier"]),dict(name="Northeast Soccer",id="123456")])
        packet=dict(phase="detail", receipts=[first], detail=detail)
        with tempfile.TemporaryDirectory() as tmp:
            store=state_snapshots.SQLiteStore(Path(tmp)/"source.db")
            def resolve(master, selected, row, **kw):
                return recover(master,selected,row,fetch=lambda _:certificate(name),**kw)
            with patch("deployment.ok_verified_filing.recover",side_effect=resolve):
                result=ok_first_pass.finish(master, scope, packet,store=store)
                self.assertEqual(result["status"],"Delinquent")
                self.assertEqual(result["reason_code"],"OK_VERIFIED_CERTIFICATE")
                self.assertTrue(result["evidence_url"])
                first["rows"].append(dict(name=name,id="456"))
                with self.assertRaises(ValueError):
                    ok_first_pass.finish(master, scope, packet,store=store)

    def test_asset_is_opt_in_and_staging_only(self):
        source=(Path(master.__file__).parent/"web-staging"/"optimized-workflows.js").read_text(encoding="utf-8")
        with patch("deployment.performance_lab.trial_identity",return_value={"permanent_staging":True}):
            staged=final_four_asset("optimized-workflows.js",source)
        self.assertIn("ok_firstpass",staged)
        self.assertIn("ccOkFirstPass==='1'",staged)
        with patch("deployment.performance_lab.trial_identity",return_value=None):
            self.assertEqual(source,final_four_asset("optimized-workflows.js",source))
