"""Offline checks at the lookup, evidence, and public formatting boundaries."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import time

import registry_snapshot_server as cc
from deployment import source_availability, short_alias_identity, kansas_row_evidence, state_snapshots


class IdentityCaptureTests(TestCase):
    def test_ca_returns_completed_negative_and_exposes_foreign_ein(self):
        org = cc.checker.Organization("GiGi\u2019s Playhouse", "85-3874604")
        negative = cc.checker.StateResult(org.organization_name, org.ein, "CA", cc.checker.STATUS_NOT_REGISTERED,
                                         cc.checker.CA_EVOKE_PUBLIC_PORTAL_URL, success=True)
        foreign = {"id":"6347850","entityName":"GIGI'S PLAYHOUSE, INC.","fein":"20-0058563"}
        with (patch.object(cc, "trial_identity", return_value=True),
              patch.object(cc.checker, "search_ca", return_value=negative),
              patch.object(cc.checker, "ca_evoke_entity_search_by_name", return_value=[foreign])):
            result = cc.search_ca_master(None, org)
            public = cc.response_data_for_lookup(result, "", org, org.organization_name, org.ein, "CA", time.perf_counter())
        self.assertEqual(public["status"], "Not Registered")
        self.assertIn("20-0058563", public["comments"])
        self.assertIn("85-3874604", public["comments"])
        self.assertFalse(public.get("matched_registry_identifier"))

    def test_arkansas_suffix_and_source_denial(self):
        full = "Temple University of the Commonwealth System of Higher Education"
        name = "Temple University of the Commonwealth System OHE"
        self.assertTrue(cc.ar_terminal_initials_match(name, [full]))
        self.assertFalse(cc.ar_terminal_initials_match(name, [full.replace("Temple", "Other")]))
        self.assertFalse(cc.ar_terminal_initials_match(name, [full.replace("Higher", "Primary")]))
        self.assertTrue(cc.ar_blocked_source_page("403 ERROR\nThe request could not be satisfied.\n<!doctype html>"))
        self.assertFalse(cc.ar_blocked_source_page("Registration Date\n<html>Access Denied</html>"))
        failed = dict(state="AR", status="Site Not Reachable", success=False, status_reason="AR_SOURCE_ACCESS_BLOCKED")
        self.assertTrue(source_availability.classify(failed)["terminal"])
        self.assertIsNone(source_availability.classify(dict(failed, confirmation_required=True)))
        self.assertIsNone(source_availability.classify(dict(failed, state="TN")))

    def test_me_address_conflict_requires_same_candidate(self):
        row = dict(name="GIGI'S PLAYHOUSE, INC.", identifier="CO15485", status="Closed / Withdrawn / Canceled",
                   url="https://www.pfr.maine.gov/ALMSOnline/ALMSQuery/ShowDetail.aspx?SearchResultToken="+"A"*32,
                   _identity_outcome="conflict")
        pending = dict(state="ME",success=False,matched_registry_name=row["name"],matched_registry_identifier=row["identifier"],
                       source_url=row["url"],status_reason="REGISTRY_ADDRESS_CONFLICT",_worker_identity_review={"records":[row]})
        self.assertTrue(short_alias_identity.visual_result(pending)["success"])
        self.assertFalse(short_alias_identity.visual_result(dict(pending, matched_registry_identifier="CO15486"))["success"])
        self.assertFalse(short_alias_identity.visual_result(dict(pending, source_url="other"))["success"])
        self.assertFalse(pending["success"])

    def test_ks_actual_candidate_reads_original_pixels(self):
        module = cc.load_ks_weekly_checker()
        row = dict(name="Gigi's Playhouse, Inc.",identifier="23-006055",ein="",status="Closed / Withdrawn / Canceled",
                   raw_status="Withdrawn",expiration=None,url=module.SNAPSHOT_SOURCE_URL)
        result = dict(state="KS",ein="85-3874604",status="Needs Review",success=False,_worker_identity_review={"records":[row]})
        with state_snapshots.CaptureRun("Gigi's Playhouse - Denver, LLC",result["ein"],"KS") as run:
            kansas_row_evidence.capture_kansas_review_or_selected(cc,result,run,time.monotonic()+20)
            self.assertTrue(run.documents)
            self.assertIn("23-006055",run.documents[0][3])
            self.assertTrue(run.documents[0][1].startswith(b"\x89PNG"))
        self.assertFalse(result["success"])

    def test_pending_tennessee_handoff_retains_selected_number(self):
        record = dict(state="TN", organization_name="Accion", ein="123456789", issued=time.time(),
                      completed=[], purpose="registration",
                      pending={"query":{"state":"TN","operation":"detail","identifier":"CO1660"}})
        for reason in ["NY_CONNECTOR_REGISTRY_TN_DETAIL_RESPONSE_PENDING", "NY_CONNECTOR_REGISTRY_TN_DETAIL_TRANSFER_FAILED"]:
            with self.subTest(reason=reason), patch.object(cc, "trial_identity", return_value=True):
                public = cc.final_four_connector_failure(record, reason, tn_candidates=[])
                self.assertFalse(public["success"])
                self.assertIn("CO1660", public["comments"])
                self.assertEqual(public["comments"], public["source_note"])
                self.assertNotIn("Browser evidence incomplete",public["comments"])
