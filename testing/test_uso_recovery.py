"""Florida and Tennessee regression checks for a completed modern search and an expired primary."""
import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment.gate55_repairs import tn_order_chapter_aliases


class UsoRecovery(unittest.TestCase):
    def florida(self, org, seconds, *responses):
        deadline = time.monotonic() + seconds
        with patch.object(master, "trial_identity", return_value=True), patch.object(
                master, "fl_shared_lookup_deadline", return_value=deadline), patch.object(
                master, "run_state_lookup", side_effect=[dict(r) for r in responses]) as run:
            result = master._run_single_state_lookup_reliably_core(org["name"], org["ein"], "FL")
        return result, run.call_count

    def exercise(self, org):
        failure = dict(state="FL", status="Site Not Reachable", success=False,
                       reason_code="FL_SOURCE_NOT_RESPONDING", fl_modern_empty_legacy_error=True)
        for final in [dict(state="FL", status="Not Registered", success=True),
                      dict(state="FL", status="Current", success=True, matched_registry_identifier="CH1055"),
                      failure]:
            result, calls = self.florida(org, 22, failure, final)
            self.assertEqual((calls, result["status"], result["success"]), (2, final["status"], final["success"]))
        for seconds, changes in [(4, {}), (21, {"fl_modern_empty_legacy_error": False}),
                                 (21, {"reason_code": "FL_CERTIFICATE_ERROR"}), (float("inf"), {})]:
            result, calls = self.florida(org, seconds, {**failure, **changes})
            self.assertEqual((calls, result["success"]), (1, False))

        name = org["name"]
        names = [name, "ABC-GREATER CITY, INC.", "ABC", name+" II"]
        self.assertEqual(tn_order_chapter_aliases(names).index("ABC"), 1)
        submitted = []
        co = "CO106"
        row = dict(name=name, identifier=co, city="ARLINGTON", region="VA",
                   aliases=[], raw_status="Expired", registration_date="12/16/1991")
        fields = {"Name":name, "CO Number":co, "Status":"Expired", "Registration Date":"12/16/1991",
                  "Expiration Date":"11/27/2025","Address":"2111 WILSON BOULEVARD ARLINGTON VA 22201",
                  "financial_count":0, "financial_periods":[]}
        def search(query):
            if query["operation"]=="detail":
                return dict(query=query,complete=True,fields=fields)
            term = query["name"]
            submitted.append(term)
            rows = [row] if term == name else []
            return dict(state="TN", query=query, complete=True, total=len(rows), rows=rows, verification_pending=False)
        with patch.object(master, "trial_identity", return_value=True), patch.object(
                master, "licensed_charity_names", return_value=(names, [])), patch.object(
                master, "identity_source_result", return_value={"filer_address":{"ein":org["ein"].replace("-",""),"city":"ARLINGTON","state":"VA"}}):
            organization = master.checker.Organization(name, org["ein"])
            with patch("deployment.gate55_repairs.tn_order_chapter_aliases", side_effect=lambda terms: terms):
                before = master.final_four_browser_lookup(organization, "TN", search)
            original_queries = list(submitted)
            submitted.clear()
            result = master.final_four_browser_lookup(organization, "TN", search)
        self.assertEqual((result.status, result.matched_registry_identifier),
                         (before.status, before.matched_registry_identifier))
        self.assertLessEqual(len(submitted), len(original_queries))
        if name == "United Service Organizations Inc.":
            self.assertEqual((result.status, result.matched_registry_identifier), ("Delinquent", co))
        self.assertIn("ABC", submitted)
        self.assertNotIn(names[1], submitted)
        self.assertEqual(submitted[0], name)

    def test_uso(self):
        self.exercise({"name":"United Service Organizations Inc.", "ein":"13-1610451"})

    @unittest.skipUnless(os.environ.get("CC_TN_ROSTER"), "Requires recorded organization roster")
    def test_recorded_controls(self):
        cases = json.loads(Path(os.environ["CC_TN_ROSTER"]).read_bytes())[:100]
        self.assertEqual(len({org["ein"] for org in cases}),100)
        for org in cases:
            with self.subTest(name=org["name"]):
                self.exercise(org)

    def test_unrelated_and_two_letter_aliases(self):
        for names in [["Legal Name", "Beta Foundation", "ABC"], ["Alpha", "XX-Chapter", "XX"]]:
            self.assertEqual(tn_order_chapter_aliases(names), names)

