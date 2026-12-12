"""Exact reviewed Oklahoma legal names can end a search, but cannot prove identity."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass as ok


class OklahomaReviewedRegistryName(unittest.TestCase):
    def test_signed_plan_and_duplicate_first_page(self):
        path = os.environ.get("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(path).read_text(encoding="utf-8-sig")) if path else [
            {"name": "Example Charity", "ein": "12-3456789"}]
        for org in cases:
            ein = org["ein"].replace("-", "")
            primary = org["name"]
            legal = primary + " Marine Habitat Foundation"
            if len(legal) > 280:
                continue
            with self.subTest(ein=ein), patch.object(master,"PUBLIC_PROFILE_CACHE",{ein:{"organization":{"name":legal,"ein":ein}}}), patch.object(master,"ok_search_plan",return_value=[primary,legal,"habitat"]), patch.object(master,"identity_review_pack",side_effect=lambda scope:scope):
                payload = dict(organization_name=primary,ein=ein,alternate_names=[legal])
                plan = ok.start(master,payload,"owner")
                self.assertEqual(plan["registry_name"],legal)
                scope=plan["token"]
                ids=["4310000001","4310000002"]
                rows=[dict(name=legal,id=i) for i in ids]
                receipt=dict(term=primary,phase="rows",rows=rows,paged=False,assisted=False)
                outcome=dict(phase="competing-filings",receipts=[receipt],inspect_candidates=True)
                self.assertEqual([f["id"] for f in ok.finish(master,scope,outcome)["filings"]],ids)
                record=dict(identifier=ids[0],name=legal,url=ok.ok_verified_filing.DETAIL_URL+ids[0])
                single=dict(phase="detail",receipts=[dict(receipt,rows=rows[:1])],detail=record)
                with patch.object(ok.ok_verified_filing, "filing_tax_id", side_effect=AssertionError("Unnecessary identity fetch")), \
                        patch.object(ok.ok_verified_filing, "recover", return_value={"status":"Current"}):
                    self.assertEqual(ok.finish(master, scope, single)["status"], "Current")
                    for value in ("00-0000001", "unreadable"):
                        with self.assertRaises(ok.FilingIdentityReview):
                            ok.finish(master, scope, dict(single, detail=dict(record, ein=value)))
                self.assertEqual(ok.start(master,dict(payload,alternate_names=[]),"owner")["registry_name"],"")

    def test_other_ein_cannot_supply_registry_name(self):
        with patch.object(master, "PUBLIC_PROFILE_CACHE", {"123456789":{"organization":{"ein":"987654321","name":"Another Filer"}}}):
            self.assertEqual(ok.cached_office(master, "123456789"), {})
