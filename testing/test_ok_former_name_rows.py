"""Source-backed Oklahoma current/former-name selection and adverse controls."""
import copy
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.environ.get("CC_OK_FORMER_NAME_TARGET", str(ROOT)))
import registry_snapshot_server as master
from deployment import ok_first_pass as ok

FIXTURES = ROOT / "testing/fixtures/ok-former-name-20261227"


class ReportedCandidateName(unittest.TestCase):
    def test_reported_original_search_keeps_current_name_for_same_filing(self):
        captured = json.loads((FIXTURES / "cerebral-palsy.json").read_bytes())
        scope, outcome = captured["scope"], captured["outcome"]
        expected = {row["id"]: row["name"] for receipt in outcome["receipts"]
                    for row in receipt["rows"] if row.get("legalNameStatus") == "legal in use"}
        result = ok.finish(master, scope, outcome)
        self.assertEqual(result["phase"], "inspect-filings")
        self.assertEqual(len(result["filings"]), 2)
        for filing in result["filings"]:
            self.assertEqual(filing["name"], expected[filing["id"]])
        self.assertNotIn("status", result)
        self.assertNotIn("success", result)


class SourceNameRows(unittest.TestCase):
    def test_independent_real_source_variants_are_order_independent(self):
        cases = json.loads((FIXTURES / "source-row-variants.json").read_bytes())
        self.assertGreaterEqual(len({c["organization"]["ein"] for c in cases}), 3)
        for case in cases:
            for rows in (case["rows"], list(reversed(case["rows"]))):
                with self.subTest(ein=case["organization"]["ein"]):
                    selected = ok.current_filing_rows(rows)
                    self.assertEqual(list(selected), [case["identifier"]])
                    self.assertEqual(selected[case["identifier"]]["name"], case["expected_current_name"])

    def test_former_name_without_source_current_name_is_not_rewritten(self):
        row = dict(id="100", name="Former Example Charity", legalNameStatus="legal former")
        self.assertEqual(ok.current_filing_rows([row])["100"], row)

    def test_different_filing_numbers_remain_separate_choices(self):
        rows = [dict(id="100", name="Example Charity", legalNameStatus="legal in use"),
                dict(id="200", name="Example Charity", legalNameStatus="legal former")]
        self.assertEqual(len(ok.current_filing_rows(rows)), 2)

    def test_conflicting_current_names_cannot_select_a_detail(self):
        rows = [dict(id="100", name="Example Charity", legalNameStatus="legal in use"),
                dict(id="100", name="Different Charity", legalNameStatus="legal in use")]
        with self.assertRaisesRegex(ValueError, "conflicting legal names in use"):
            ok.current_filing_rows(rows)

    def test_missing_name_status_retains_existing_strict_binding(self):
        rows = [dict(id="100", name="Current Example", legalNameStatus="legal in use"),
                dict(id="100", name="Unknown Example")]
        self.assertEqual(ok.current_filing_rows(rows)["100"], rows[-1])

    def test_candidate_details_still_require_exact_identifier_url_and_name(self):
        captured = json.loads((FIXTURES / "cerebral-palsy.json").read_bytes())
        scope, original = captured["scope"], captured["outcome"]
        plan = ok.finish(master, scope, original)
        details = [dict(identifier=f["id"], name=f["name"],
                        url=ok.ok_verified_filing.DETAIL_URL + f["id"]) for f in plan["filings"]]
        for change in ({"identifier": "999"}, {"name": "Unrelated Charity"},
                       {"url": "https://example.com/record"}):
            outcome = copy.deepcopy(original)
            outcome["candidate_details"] = copy.deepcopy(details)
            outcome["candidate_details"][0].update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "candidate detail differs"):
                ok.finish(master, scope, outcome)


if __name__ == "__main__":
    unittest.main()
