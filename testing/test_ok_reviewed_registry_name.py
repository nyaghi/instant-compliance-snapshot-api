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
            with self.subTest(ein=ein), patch.object(ok.ok_verified_filing,"reviewed_registry_name",return_value=legal), patch.object(master,"ok_search_plan",return_value=[primary,legal,"habitat"]), patch.object(master,"identity_review_pack",side_effect=lambda scope:scope):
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
                with patch.object(ok.ok_verified_filing,"filing_tax_id",return_value=("000000000","registry detail")), self.assertRaises(ok.FilingIdentityReview):
                    ok.finish(master,scope,single)
                self.assertEqual(ok.start(master,dict(payload,alternate_names=[]),"owner")["registry_name"],"")

    def test_turtle_name_is_bound_to_reviewed_ein(self):
        self.assertEqual(ok.ok_verified_filing.reviewed_registry_name("200785702"),"the turtle survival alliance foundation")
        self.assertFalse(ok.ok_verified_filing.reviewed_registry_name("000000000"))
