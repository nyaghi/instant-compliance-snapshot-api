"""Oklahoma coverage must remain bound to the actual submitted search plan."""
import json
import os
from pathlib import Path
import re
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from deployment import ok_first_pass, search_history
from deployment.state_snapshots import SQLiteStore


class PartialCoverage(unittest.TestCase):
    def test_current_and_former_labels_on_same_filing(self):
        import registry_snapshot_server as master
        scope = dict(kind="ok-first-pass-v1", terms=["Easter Seals"], name="Easter Seals",
                     alternate_names=[], ein="362171729", issued=time.time(), id=str(uuid.uuid4()))
        current = dict(name="EASTER SEALS, INC.", id="4300594455", legalNameStatus="legal in use")
        former = dict(current, legalNameStatus="legal former")
        rows = [current, former, dict(former, name="NATIONAL EASTER SEAL SOCIETY, INC."),
                dict(name="EASTER SEALS FOUNDATION", id="4312400968"),
                dict(name="EASTER SEALS OKLAHOMA, INC.", id="4300599460")]
        detail = dict(name=current["name"], identifier=current["id"], ein=scope["ein"])
        outcome = dict(phase="detail", detail=detail, receipts=[
            dict(term="Easter Seals", phase="rows", rows=rows, paged=False, assisted=False)])
        with patch.object(ok_first_pass.ok_verified_filing, "recover", return_value={}) as recover:
            ok_first_pass.finish(master, scope, outcome)
            self.assertEqual(recover.call_args.args[1]["identifier"], current["id"])
            rows.append(dict(current, id="4300000000"))
            with self.assertRaisesRegex(ValueError, "unique matching record"):
                ok_first_pass.finish(master, scope, outcome)
            recover.assert_called_once()

    def test_observed_terms_and_missing_receipts(self):
        roster_path = os.environ.get("CC_OK_TEST_ROSTER")
        roster = json.loads(Path(roster_path).read_text(encoding="utf-8-sig")) if roster_path else [
            {"name": "Sample organization", "ein": "123456789"}]
        with tempfile.TemporaryDirectory() as root:
            store = SQLiteStore(Path(root) / "archive.db")
            for org in roster:
                name = org["name"]
                terms = [name, name + " alternate", name + " other"]
                scope = dict(kind="ok-first-pass-v1", terms=terms, name=name, alternate_names=[],
                             ein=re.sub(r"\\D", "", org["ein"]), issued=time.time(), id=str(uuid.uuid4()))
                for n, submitted, reason in [(0, True, "verification"), (1, True, "verification"),
                                             (2, False, "deadline")]:
                    pages = [dict(term=t, phase="rows") for t in terms[:n]]
                    out = dict(phase="partial", pages=pages, term=terms[n], submitted=submitted, reason=reason)
                    result = ok_first_pass.finish(None, scope, out, store=store)
                    self.assertFalse(result["success"])
                    self.assertEqual(result["status"], "Site Not Reachable" if reason == "verification" else "Unable to Confirm")
                    ident = result["search_history_url"].split("/")[2]
                    _, doc, _ = search_history.loaded(ident, store)
                    self.assertTrue(doc["incomplete_search"])
                    self.assertEqual([q["query"]["name"] for q in doc["queries"]], terms[:n+submitted])
                    self.assertTrue(all(q["returned_rows"] is None for q in doc["queries"]))
                    self.assertFalse(doc["snapshot_url"])
                    for invalid in (dict(out, term="wrong"), dict(out, submitted=1),
                                    dict(out, pages=[dict(term=terms[0], phase="verification")])):
                        with self.assertRaises(ValueError):
                            ok_first_pass.finish(None, scope, invalid, store=store)
                full = [dict(term=t, phase="empty", rows=[], paged=False, assisted=False) for t in terms]
                self.assertEqual(ok_first_pass.finish(None, scope, dict(phase="complete", receipts=full),
                                                     store=store)["status"], "Not Registered")
                with self.assertRaises(ValueError):
                    ok_first_pass.finish(None, scope, dict(phase="complete", receipts=full[:2]), store=store)
