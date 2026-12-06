"""First-pass checks for an unsubmitted OK form and an expired Florida charity card."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import registry_snapshot_server as cc
from deployment.ok_source import SEARCH_URL
from testing import test_gates57_63_open_repairs as prior


def verification_case(name, ein, official_post=False):
    page = MagicMock()
    page.url = SEARCH_URL
    observed = []
    page.on.side_effect = lambda event, callback: observed.append(callback)
    def wait(*args, **kwargs):
        def send(url, kind, method):
            observed[0](SimpleNamespace(url=url, resource_type=kind, method=method, frame=page.main_frame))
        send("https://challenges.cloudflare.com/", "xhr", "GET")
        if official_post:
            send(SEARCH_URL, "document", "POST")
        raise cc.checker.PlaywrightTimeoutError("Page.wait_for_function: Timeout 12000ms exceeded.")
    page.wait_for_function.side_effect = wait
    org = cc.checker.Organization(name, ein)
    module = SimpleNamespace(SearchResult=lambda **kw: SimpleNamespace(**kw), STATUS_UNKNOWN="Unknown",
                             find_visible_input=lambda *args: page.locator("input").first)
    with patch.object(cc, "ok_click_name_search_ok_button", return_value=True):
        result = cc.search_ok_precise(page, org, module)
    page.remove_listener.assert_called_once_with("request", observed[0])
    return result


class NortheastSourceTests(unittest.TestCase):
    def test_only_unsubmitted_verification_gets_handoff(self):
        result = verification_case("Northeast Hospital Corporation", "042121317")
        self.assertEqual(result.reason_code, "OK_SEARCH_VERIFICATION_PENDING")
        mapped = cc.copy_external_result(cc.checker.Organization("Northeast Hospital Corporation", "042121317"), "OK", result)
        self.assertFalse(mapped.success)
        self.assertFalse(mapped.matched_registry_identifier or mapped.matched_registry_name)
        self.assertIn("No results were received", cc.comments_for_result(mapped, "", cc.public_status(mapped)))
        submitted = verification_case("Northeast Hospital Corporation", "042121317", True)
        self.assertNotEqual(getattr(submitted, "reason_code", ""), result.reason_code)

    def test_current_record_takes_precedence_over_historical_card(self):
        from testing.capacity_lab.test_fl_business_lookup import source,card
        name = "Northeast Hospital Corporation"
        html = source(card(name=name, identifier="CH67118", status="Not Soliciting", expiry="12/28/23"))
        harness = prior.OpenIssueRepairs()
        result, _, _ = harness.run_florida(name, html)
        self.assertEqual(cc.public_status(result), "Not Registered")
        self.assertIn("CH67118", cc.comments_for_result(result, "", "Not Registered"))
        result, _, _ = harness.run_florida(name, html, primary_rows=[{"text":f"Business Name {name} License/Registration Number CH98765 Expiration Date 12/31/2028 Status Registered"}])
        self.assertEqual(result.matched_registry_identifier, "CH98765")
        self.assertNotIn("CH67118", result.source_note)


    def test_florida_retry_preserves_official_error_on_incomplete_result(self):
        from testing.test_uso_recovery import UsoRecovery
        org = {"name": "Northeast Hospital Corporation", "ein": "042121317"}
        failure = dict(state="FL", status="Site Not Reachable", success=False,
                       reason_code="FL_SOURCE_NOT_RESPONDING", fl_modern_empty_legacy_error=True)
        incomplete = dict(state="FL", status="Site Not Reachable", success=False,
                          reason_code="FL_INCOMPLETE_SEARCH")
        result, calls = UsoRecovery().florida(org, 22, failure, incomplete)
        self.assertEqual(calls, 2)
        self.assertIn("application error on the first attempt", result["comments"])
        self.assertFalse(result["success"])
