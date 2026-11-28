"""Offline release controls using recorded organization inputs and paired source fixtures."""
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, skipUnless

import registry_snapshot_server as cc
from deployment import kansas_row_evidence, short_alias_identity, source_visual_adapters, state_snapshots
from testing import test_ca_documented_identity as ca_controls


@skipUnless(os.environ.get("CC_TN_ROSTER"), "Provide the recorded organization roster")
class BoundedControls(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orgs = json.loads(Path(os.environ["CC_TN_ROSTER"]).read_bytes())[:100]
        assert len({o["ein"] for o in cls.orgs}) == 100

    def test_registered_name_for_same_ein_only(self):
        for actual in self.orgs:
            family = actual["name"] + " Community Foundation"
            ein = re.sub(r"\D", "", actual["ein"])
            legal = family + " - Denver, LLC"
            office = dict(address_role="organization", filing_id="1", ein=ein, names=[legal])
            source = dict(source="CO", complete=True, organization_records=[office])
            current = dict(name=legal, verified=True, evidence=[dict(source="Colorado",type="Registered name")])
            with self.subTest(ein=ein):
                self.assertEqual(cc.discovery_affiliate_name(family,ein,[source],[current]),legal)
                group = dict(source="IRS",complete=False,group_identity=dict(ein=ein,group=family,subordinate="Denver Chapter"))
                self.assertEqual(cc.discovery_chapter_scope(family,ein,[group]),"Denver Chapter")
                self.assertEqual(cc.discovery_chapter_scope(family,"000000001",[group]),"")
                self.assertEqual(cc.discovery_chapter_scope(legal,ein,[group]),"")
                if "D/B/A" in family:
                    self.assertFalse(cc.separator_entity_scope_gap(family+" - Denver Chapter", family, ein))
                else:
                    self.assertTrue(cc.separator_entity_scope_gap(family+" - Denver Chapter", family, ein))
                for wrong in [dict(source, complete=False),dict(source,organization_records=[dict(office,ein="999999999")])]:
                    self.assertEqual(cc.discovery_affiliate_name(family,ein,[wrong],[current]),"")
                self.assertEqual(cc.discovery_affiliate_name(family,ein,[source],[dict(current,identity_conflict=True)]),"")
                self.assertEqual(cc.discovery_affiliate_name(legal,ein,[source],[current]),"")
                self.assertEqual(cc.discovery_affiliate_name(family,ein,[source],[dict(current,historical=True)]),"")

    def test_ca_foreign_ein_and_ar_suffix(self):
        for i, o in enumerate(self.orgs):
            with self.subTest(ein=o["ein"]):
                entity=dict(id=str(9000000+i),entityName=o["name"],fein="99-9999999")
                result,calls=ca_controls.ReviewedCaliforniaIdentityTests().replay(entity,o["ein"],[])
                self.assertEqual(result.status_reason,"CA_OTHER_ENTITY_EIN")
                self.assertEqual(calls,0)
                self.assertEqual(cc.ca_master_name_identity(cc.checker.Organization(o["name"],o["ein"]),dict(entity,fein=o["ein"])),"accepted")
                prefix=o["name"]+" University of the Commonwealth System"
                self.assertTrue(cc.ar_terminal_initials_match(prefix+" OHE",[prefix+" of Higher Education"]))
                self.assertFalse(cc.ar_terminal_initials_match(prefix+" OHE",[prefix+" of Secondary Education"]))

    def test_maine_and_sc_source_binding(self):
        for i, o in enumerate(self.orgs):
            me=dict(name=o["name"],identifier="CO"+str(14100+i),url="https://www.pfr.maine.gov/ALMSOnline/ALMSQuery/ShowDetail.aspx?SearchResultToken="+"A"*32, status="Current",_identity_outcome="conflict")
            pending=dict(state="ME",success=False,matched_registry_name=o["name"],matched_registry_identifier=me["identifier"],source_url=me["url"],status_reason="REGISTRY_ADDRESS_CONFLICT",_worker_identity_review={"records":[me]})
            with self.subTest(ein=o["ein"]):
                self.assertTrue(short_alias_identity.visual_result(pending)["success"])
                self.assertFalse(short_alias_identity.visual_result(dict(pending,matched_registry_identifier="CO0"))["success"])
                url="https://search.scsos.com/charities"
                sc=dict(name=o["name"],identifier="P"+str(20000+i),url=url,status="Current",ein="",_identity_outcome="possible")
                for expected,row in [(True,sc),(False,dict(sc,identifier="bad")),(False,dict(sc,ein="99-9999999"))]:
                    run=SimpleNamespace(ein=re.sub(r"\D","",o["ein"]),visual_adapter_facts=[])
                    data=dict(state="SC",ein=o["ein"],source_url=url,success=False,reason_code="SC_SCOPE_CANDIDATE_REVIEW",_worker_identity_review={"records":[row]})
                    source_visual_adapters.capture_selected_sc_source(cc,data,run,time.monotonic())
                    self.assertEqual(bool(run.visual_adapter_facts),expected)
                    self.assertFalse(data["success"])

    def test_100_actual_kansas_organization_row_images(self):
        root = Path(cc.__file__).parent/"downloadable-data"
        source = cc.load_ks_weekly_checker()
        rows = json.loads((root/"KS-original-row-images.json").read_bytes())["rows"]
        seen=set()
        for row in rows:
            if row["name"] in seen or not re.fullmatch(r"\d{2}-\d{6}",row["identifier"]):
                continue
            seen.add(row["name"])
            exp=datetime.strptime(row["expiration"],"%m/%d/%Y").date().isoformat() if row["expiration"] else ""
            candidate=dict(name=row["name"],identifier=row["identifier"],ein="",url=source.SNAPSHOT_SOURCE_URL,
                           status="Current",raw_status=row["raw_status"],expiration=exp)
            ein=self.orgs[len(seen)-1]["ein"]
            with self.subTest(identifier=row["identifier"]),state_snapshots.CaptureRun(row["name"],ein,"KS") as run:
                pending=dict(state="KS",ein=ein,success=False,status="Needs Review",_worker_identity_review={"records":[candidate]})
                kansas_row_evidence.capture_kansas_review_or_selected(cc,pending,run,time.monotonic()+12)
                self.assertEqual(len(run.documents),1)
                self.assertTrue(run.documents[0][1].startswith(b"\x89PNG"))
                self.assertIn(row["identifier"],run.documents[0][3])
                self.assertFalse(pending["success"])
            if len(seen)==100:break
        self.assertEqual(len(seen),100)
