"""Signed Oklahoma candidate choices and Michigan same-run proof reuse."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as cc
from deployment import ok_first_pass as ok, state_snapshots


class Review(unittest.TestCase):
    def test_candidates_decisions_and_undo(self):
        roster_path = os.getenv("CC_OK_TEST_ROSTER")
        roster = json.loads(Path(roster_path).read_bytes()) if roster_path else [{"name":"Review Foundation","ein":"12-3456789"}]
        with tempfile.TemporaryDirectory() as temp:
            store = state_snapshots.SQLiteStore(Path(temp)/"test.db")
            with patch.object(cc, "trial_identity", return_value={"permanent_staging": True}), patch.object(cc, "NY_CONNECTOR_SIGNING_KEY","x"*40), patch.object(cc,"log_event"):
                for org in roster:
                    name, ein = org["name"], org["ein"].replace("-","")
                    scope = dict(ein=ein, name=name, issued=time.time(), terms=[name], alternate_names=[], id="a"*32)
                    rows = [dict(id=i,name=name) for i in ("123","456","789")]
                    outcome = dict(phase="complete",receipts=[dict(term=name,rows=rows,paged=False,phase="rows",assisted=False)])
                    review = ok.FilingIdentityReview("Compare these filings.")
                    review.candidates = [(r["id"],name,None) for r in rows[:2]] + [("789",name,{"ein":"00-0000000"})]
                    data = ok.review_choices(cc,scope,outcome,review,store=store)
                    options = data["identity_review"]
                    self.assertTrue(options["exclusive"])
                    first, second = options["candidates"]
                    self.assertEqual([first["identifier"],second["identifier"]],["123","456"])
                    decision = dict(state="OK",ein=ein,token=options["token"],candidate_id=first["id"],action="accept")
                    selected = cc.resolve_identity_review(decision,"operator","device")
                    self.assertEqual(selected["matched_registry_identifier"],"123")
                    self.assertNotEqual(selected["status"],"Current")
                    cleared = cc.resolve_identity_review(dict(decision,action="clear",token=selected["identity_review"]["token"]),"operator","device")
                    self.assertTrue(all(not r["decision"] for r in cleared["identity_review"]["candidates"]))
                    partial = cc.resolve_identity_review(dict(decision,action="reject"),"operator","device")
                    final = cc.resolve_identity_review(dict(decision,action="reject",candidate_id=second["id"],token=partial["identity_review"]["token"]),"operator","device")
                    self.assertEqual(final["status"],"Not Registered")

    def test_different_regional_universities(self):
        name = "University of Example Foundation"
        keys = {ok.filing_identity_key(name)}
        self.assertTrue(ok.regional_university_variant("University of West Example Foundation Inc.", keys))
        self.assertFalse(ok.regional_university_variant("University of West Example Medical Center", keys))

    def test_confirmed_empty_uses_one_shared_name_budget(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from testing.test_mi_negative_confirmation import EMPTY, RESULTS
        roster_path = os.getenv("CC_OK_TEST_ROSTER")
        roster = json.loads(Path(roster_path).read_bytes()) if roster_path else [{"name":"Test","ein":"12-3456789"}]
        for row in roster:
            ein = cc.format_ein(row["ein"])
            org = cc.checker.Organization(cc.canonical_name_punctuation(row["name"]), ein)
            session = MagicMock()
            session.get.return_value.text = ""
            session.post.side_effect = [MagicMock(text=""),SimpleNamespace(status_code=200,url=RESULTS,history=[],
                text=EMPTY.replace("63-1135091",ein),raise_for_status=lambda:None)]
            retry = MagicMock(return_value=SimpleNamespace(success=True,reason_code="MI_BROWSER_EIN_NO_MATCH",source_attempts=[]))
            with patch.object(cc.curl_requests,"Session",return_value=session), patch.object(cc,"trial_identity",return_value=True), patch.object(cc,"mi_name_http_empty_queries",return_value=[]) as names:
                result=cc.search_mi_http_completion_probe(org,time.perf_counter()+100,retry_empty_ein=retry)
            retry.assert_called_once()
            names.assert_called_once()
            self.assertEqual(result._cc_mi_completed_exact_ein_empty,(org.organization_name,ein.replace("-","")))
            self.assertGreaterEqual(result._cc_mi_light_name_deadline-names.call_args.args[3],13)
