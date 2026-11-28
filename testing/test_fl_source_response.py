"""Exercise the real Florida orchestration with controlled source responses."""
import json
import os
import unittest
from pathlib import Path

from deployment.fl_initial_recovery import charity_application_error
from testing.test_fl_initial_recovery import run_case
from testing import test_fl_registry_migration as migration_tests
from deployment.state_snapshots import CaptureRun
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import registry_snapshot_server as cc

ERROR = ("https://csapp.fdacs.gov/CSPublicApp/ErrorPage/GeneralError.aspx"
         "?aspxerrorpath=/CSPublicApp/CheckACharity/CheckACharity.aspx")


class SourceResponse(unittest.TestCase):
    def test_only_documented_source_error(self):
        self.assertTrue(charity_application_error(ERROR))
        for value in [None, "https://[", ERROR.replace("https:", "http:"),
                      ERROR.replace("csapp.fdacs.gov", "example.com"),
                      ERROR.replace("CheckACharity.aspx", "Business.aspx"),
                      ERROR.replace("GeneralError", "NotFound"), ERROR + "&aspxerrorpath=x"]:
            self.assertFalse(charity_application_error(value))

    @unittest.skipUnless(os.getenv("CC_TN_ROSTER"), "Recorded roster required")
    def test_100_recorded_organizations(self):
        roster = json.loads(Path(os.environ["CC_TN_ROSTER"]).read_bytes())[:100]
        self.assertEqual(len({org["ein"] for org in roster}), 100)
        for org in roster:
            with self.subTest(ein=org["ein"]):
                base, *_ = run_case(org)
                healthy, *_ = run_case(org, migration=True)
                self.assertTrue(healthy.success)
                self.assertEqual((healthy.success, healthy.status, healthy.matched_registry_identifier),
                                 (base.success, base.status, base.matched_registry_identifier))
                failed, visits, wire, *_ = run_case(org, migration=True, application_error=ERROR)
                self.assertFalse(failed.success)
                self.assertEqual(failed.reason_code, "FL_SOURCE_NOT_RESPONDING")
                self.assertIn("application error", failed.source_note)
                self.assertEqual(len(visits), 1)
                self.assertFalse(wire)
                stalled, visits, wire, elapsed, *_ = run_case(
                    org, migration=True, first_error=TimeoutError("waiting for headers"), unavailable=True)
                self.assertFalse(stalled.success)
                self.assertEqual(len(wire), 1)
                self.assertLessEqual(wire[0]["timeout"], 4.1)
                self.assertLess(elapsed, 21.5)

    def test_new_empty_registry_cannot_override_legacy_error(self):
        harness = migration_tests.FloridaMigration()
        harness.setUp()
        legacy = harness.old("Site Not Reachable")
        legacy.reason_code = "FL_SOURCE_NOT_RESPONDING"
        result, _ = harness.merge(legacy, {harness.org.organization_name: migration_tests.document(harness.org.organization_name)},
                                  legacy_complete=False)
        self.assertEqual(result.status, "Site Not Reachable")

    def test_passive_redirect_is_bound_to_current_main_frame_and_original_form(self):
        org = cc.checker.Organization("A Regional Charity", "12-3456789")
        page = MagicMock()
        callbacks = {}
        page.on.side_effect = callbacks.__setitem__
        def inspect(page, org, transport, *, migration):
            previous = SimpleNamespace(url=cc.FL_CHECK_A_CHARITY_URL)
            def event(frame, source, resource="document"):
                return SimpleNamespace(resource_type=resource, frame=frame, url=ERROR, redirected_from=source)
            for request in (event(object(), previous), event(page.main_frame, None),
                            event(page.main_frame, previous, "image"),
                            event(page.main_frame, SimpleNamespace(url="https://example.org/"))):
                callbacks["request"](request)
                self.assertFalse(transport.charity_application_failed)
            callbacks["request"](event(page.main_frame, previous))
            self.assertTrue(transport.charity_application_failed)
            return object()
        with CaptureRun(org.organization_name, org.ein, "FL") as run:
            run.semantic_history_scope = True
            token = cc.LAB_LOOKUP_MODE_CONTEXT.set("standard")
            try:
                with patch.object(cc, "trial_identity", return_value={"permanent_staging": True}), \
                        patch.object(cc, "search_fl_with_transport", side_effect=inspect), \
                        patch("deployment.fl_registry_migration.MigrationCheck") as migration:
                    cc.search_fl(page, org)
                    migration.return_value.close.assert_called_once()
            finally:
                cc.LAB_LOOKUP_MODE_CONTEXT.reset(token)
        page.remove_listener.assert_called_once_with("request", callbacks["request"])
