import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass as ok, ok_verified_filing
from testing.test_ok_verified_filing import case


class CertificateHandoff(unittest.TestCase):
    def test_signed_decision_is_limited_to_identity_after_incomplete_certificate(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        orgs = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [dict(name="Sample College", ein="123456789")]
        owner = ["qa@example.org", "qa-device"]
        with patch.object(master, "trial_identity", return_value={"permanent_staging": True}), \
             patch.object(master, "NY_CONNECTOR_SIGNING_KEY", "local-test-key" * 4), patch.object(master, "log_event"), \
             patch.object(master, "ok_certificate_expiration", return_value=(None, "The certificate's identity and stated expiration could not both be confirmed.")):
            from testing.test_ok_verified_filing import certificate
            for i, org in enumerate(orgs, 1):
                ein = org["ein"].replace("-", "")
                name = org["name"]
                scope, detail = case(name, ein, str(4100000000 + i))
                scope.update(kind="ok-first-pass-v1", owner=owner, terms=[name], issued=int(time.time()), alternate_names=[])
                receipt = dict(term=name, phase="rows", rows=[dict(id=detail["identifier"], name=name)], paged=False, assisted=False)
                outcome = dict(phase="detail", detail=detail, receipts=[receipt])
                with self.subTest(ein=ein):
                    raw = certificate(name)
                    original = ok_verified_filing.recover(master, scope, detail, fetch=lambda _: raw)
                    self.assertNotIn("identity_review", original)
                    result = ok.certificate_review(master, scope, outcome, original)
                    review = result["identity_review"]
                    self.assertEqual(review["candidates"][0]["identifier"], detail["identifier"])
                    self.assertEqual(result["certificate_url"], original["source_url"])
                    decision = dict(token=review["token"], candidate_id=review["candidates"][0]["id"], ein=ein, state="OK")
                    with self.assertRaises(ValueError):
                        master.resolve_identity_review(dict(decision, action="accept"), owner[0], "other-device")
                    for action in ("accept", "reject", "clear"):
                        row = master.resolve_identity_review(dict(decision, action=action), *owner)
                        self.assertFalse(row["success"])
                        self.assertFalse(row.get("computed_due_date"))
                        self.assertEqual(row["certificate_url"], original["source_url"])
                        if action == "accept":
                            self.assertIn("Identity confirmed; expiration unverified", row["comments"])
                        elif action == "reject":
                            self.assertIn("search is incomplete", row["comments"])
                        else:
                            self.assertTrue(row["confirmation_required"])
                        decision["token"] = row["identity_review"]["token"]
                    different = dict(detail, ein="000000000")
                    self.assertIs(ok.certificate_review(master, scope, dict(outcome, detail=different), original), original)
                    completed = dict(original, reason_code="OK_VERIFIED_CERTIFICATE", status="Current", success=True)
                    self.assertIs(ok.certificate_review(master, scope, outcome, completed), completed)
