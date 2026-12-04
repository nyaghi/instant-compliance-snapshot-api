"""A stalled CO detail may resume on a different, already reviewed literal."""
from unittest.mock import patch
import unittest

import registry_snapshot_server as app
from testing import run_final_four_continuation_guardrails as fixtures


class TennesseeDeferredDetail(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ContinuationControls()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.name = "United Service Organizations Inc."
        self.alias = "UNITED SERVICE ORGANIZATIONS, INC"
        self.identifier = "CO106"
        self.card = dict(name=self.alias + ".", identifier=self.identifier, city="ARLINGTON",
                         region="VA", aliases=[], raw_status="Expired", registration_date="12/16/1991")
        self.reason = "NY_CONNECTOR_REGISTRY_TN_DETAIL_RESPONSE_PENDING"
        self.enterContext(patch.object(app, "licensed_charity_names", return_value=([self.name, self.alias], [])))
        self.enterContext(patch.object(app, "identity_source_result", return_value={
            "filer_address": {"ein": "131610451", "city": "Arlington", "state": "VA"}}))

    def start(self, protocol):
        code, response = self.fixture.request(dict(action="start", state="TN", organization_name=self.name,
            ein="13-1610451", alternate_names=[self.alias], mode="standard", recovery_protocol=protocol))
        self.assertEqual(code, 200)
        return response

    def grid(self, previous, cards):
        code, response = self.fixture.advance(previous, dict(state="TN", query=previous["query"],
            rows=cards, total=len(cards), complete=True, verification_pending=False))
        self.assertEqual(code, 200)
        return response

    def fail(self, previous):
        code, response = self.fixture.request(dict(action="fail", reason=self.reason,
            query_id=previous["query_id"], check_token=previous["check_token"]))
        self.assertEqual(code, 200)
        return response

    def recover(self):
        first = self.grid(self.start("tn-reviewed-detail-v1"), [self.card])
        self.assertEqual(first["query"]["identifier"], self.identifier)
        second = self.fail(first)
        self.assertEqual(second["recovery"]["action"], "fresh_browser")
        self.assertEqual(second["query"]["name"], self.alias)
        self.assertLessEqual(second["lookup_remaining_ms"], 120000)
        return second

    def test_matching_detail_after_recovery(self):
        detail = self.grid(self.recover(), [self.card])
        fields = {"Name": self.card["name"], "CO Number": self.identifier, "Status": "Expired",
                  "Registration Date": "12/16/1991", "Expiration Date": "11/27/2026",
                  "Address": "2111 WILSON BOULEVARD ARLINGTON VA 22201",
                  "financial_count": 0, "financial_periods": []}
        code, response = self.fixture.advance(detail, dict(query=detail["query"], complete=True, fields=fields))
        self.assertEqual(code, 200)
        self.assertEqual(response["result"]["matched_registry_identifier"], self.identifier)
        self.assertEqual(response["result"]["status"], "Delinquent")

    def test_second_failure_and_missing_or_changed_record_stay_incomplete(self):
        retry = self.recover()
        for result in (self.fail(self.grid(retry, [self.card])), self.grid(retry, []),
                       self.grid(retry, [dict(self.card, city="ATLANTA")])):
            self.assertEqual(result["phase"], "complete")
            self.assertFalse(result["result"]["success"])

    def test_old_client_finishes_safely(self):
        final = self.fail(self.grid(self.start("il-fresh-page-v1"), [self.card]))
        self.assertEqual(final["phase"], "complete")
        self.assertFalse(final["result"]["success"])


    def test_suffix_free_literal_when_reviewed_names_are_other_brands(self):
        name = "U.S. Committee for Refugees and Immigrants, Inc."
        card = dict(self.card, name=name, identifier="CO2877")
        with patch.object(app, "licensed_charity_names", return_value=([name, "Other Historical Brand"], [])):
            code, response = self.fixture.request(dict(action="start", state="TN", organization_name=name,
                ein="13-1878704", alternate_names=["Other Historical Brand"], mode="standard",
                recovery_protocol="tn-reviewed-detail-v1"))
            self.assertEqual(code, 200)
            detail = self.grid(response, [card])
            recovery = self.fail(detail)
            self.assertEqual(recovery["query"]["name"], "U.S. Committee for Refugees and Immigrants")
            self.assertEqual(recovery["recovery"]["attempt"], 1)
            changed = self.grid(recovery, [dict(card, identifier="CO2878")])
            self.assertFalse(changed["result"]["success"])

    def test_only_observed_primary_spellings_can_end_adverse_search(self):
        primary = "Matthew 25: Ministries"
        record = dict(name="MATTHEW 25 MINISTRIES, INC", identifier="CO42993",
                      expiration=app.date(2026, 6, 30), raw_status="Expired")
        self.assertTrue(app.tn_primary_search_settled(primary, record, primary, ["Matthew 25 Ministries"]))
        for alias in ("Matthew 25 Ministries Foundation", "M25M", "Matthew-25 Ministries"):
            self.assertFalse(app.tn_primary_search_settled(primary, record, primary, [alias]))
        self.assertFalse(app.tn_primary_search_settled(primary, dict(record, expiration=None), primary, []))


    def test_exact_co_recovery_needs_no_alternate_and_binds_both_records(self):
        name = "Children's Hunger Fund"
        card = dict(self.card, name=name, identifier="CO15327", city="SYLMAR", region="CA", raw_status="Active")
        with patch.object(app, "licensed_charity_names", return_value=([name], [])):
            code, first = self.fixture.request(dict(action="start", state="TN", organization_name=name,
                ein="95-4335462", alternate_names=[], mode="standard", recovery_protocol="tn-co-detail-v1"))
            self.assertEqual(code, 200)
            detail = self.grid(first, [card])
            again = self.fail(detail)
            self.assertEqual(again["query"], {"state":"TN", "operation":"search", "identifier":"CO15327"})
            self.assertEqual(again["recovery"]["attempt"], 1)
            self.assertLessEqual(again["lookup_remaining_ms"], 120000)
            for cards in ([], [dict(card, identifier="CO123")], [dict(card, city="OTHER")],
                          [dict(card, name="Another Charity")], [dict(card,raw_status="Expired")],
                          [card,dict(card,identifier="CO123")]):
                with self.subTest(cards=cards):
                    self.assertFalse(self.grid(again, cards)["result"]["success"])
            selected = self.grid(again, [card])
            self.assertEqual(selected["query"], detail["query"])
            self.assertFalse(self.fail(selected)["result"]["success"])
            fields={"Name":name, "CO Number":"CO15327", "Status":"Active", "Registration Date":"07/16/2010",
                    "Expiration Date":"09/30/2027","Address":"13931 BALBOA BLVD. SYLMAR CA 91342",
                    "financial_count":1,"financial_periods":["06/30/2025"]}
            for query in (detail,selected):
                code, final=self.fixture.advance(query,dict(query=query["query"],complete=True,fields=fields))
                self.assertEqual(code,200)
                self.assertEqual(final["result"]["matched_registry_identifier"],"CO15327")
                self.assertEqual(final["result"]["status"],"Current")
