"""Guard the staged first-pass route, coverage checks, and negative evidence."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass, search_history, state_snapshots
from deployment.performance_lab import final_four_asset


def empty(term):
    return dict(term=term, phase="empty", rows=[], assisted=False, paged=False)


class FilingHeaderBinding(unittest.TestCase):
    def test_name_value_must_be_adjacent_confident_and_unambiguous(self):
        from deployment.ok_verified_filing import filing_header_lines
        def word(x, y, width, text, confidence=.99):
            box = [[x,y],[x+width,y],[x+width,y+20],[x,y+20]]
            return [box,text,confidence]
        label = word(10,24,103,"Organization Name:")
        target = word(116,18,90,"Family Focus")
        number = word(490,18,140,"FEIN: 36-2166998")
        joined = "Organization Name: Family Focus"
        self.assertIn(joined,filing_header_lines([target,number,label]))
        for candidate in [word(116,45,90,"Family Focus"),word(175,18,90,"Family Focus"),
                          word(116,18,90,"Family Focus",.65)]:
            self.assertNotIn(joined,filing_header_lines([candidate,number,label]))
        self.assertNotIn(joined,filing_header_lines([target,word(117,20,30,"Other"),label]))


class SearchTermOrder(unittest.TestCase):
    def test_prefer_specific_existing_fallback_without_adding_searches(self):
        choose = ok_first_pass.first_page_terms
        name = "Augustana College"
        plan = [name, "Augustana", "college", "Augustana College Inc", "Augustanas College"]
        self.assertEqual(choose(plan, name, ["Augustana-College"]), [name, "Augustana", "Augustana College Inc"])
        self.assertEqual(choose(plan[:3], name, []), plan[:3])
        self.assertEqual(choose([name, "college", "fund", "Other Society"], name, []),
                         [name, "college", "fund"])
        name = "Annie E. Casey Foundation"
        alias = "Casey, Annie E. Foundation, Inc"
        plan = [name, alias, "Annie E Casey Foundation Inc", "annie", "casey"]
        self.assertEqual(choose(plan, name, [alias]), [name, alias, "casey"])
        self.assertEqual(choose(plan, name, []), plan[:3])


class FirstPassRoute(unittest.TestCase):
    def test_exact_name_with_distinct_rivals_and_unchanged_date_guards(self):
        cases = json.loads(Path(os.environ["CC_OK_TEST_ROSTER"]).read_bytes()) if os.getenv("CC_OK_TEST_ROSTER") else [{"name":"Example Health","ein":"000000001"}]
        for org in cases:
            root = org["name"]
            selected = root + " Foundation of America"
            rival = {"name": root + " Foundation of Oklahoma", "id":"200"}
            with self.subTest(name=root):
                self.assertTrue(ok_first_pass.distinct_registry_names(selected, [rival], [selected]))
                self.assertFalse(ok_first_pass.distinct_registry_names(selected, [rival], [selected, rival["name"]]))
                self.assertFalse(ok_first_pass.distinct_registry_names(selected, [{"name":selected + " Chapter"}], [selected]))
                target = root + " Research Foundation"
                self.assertTrue(ok_first_pass.distinct_registry_names(target, [{"name":root + " Research Society"}], [target]))
                self.assertFalse(ok_first_pass.distinct_registry_names(target, [{"name":root + " Research Foundation II"}], [target]))
                text = "CERTIFICATE OF REGISTRATION Registration of " + root + " has been filed and will expire on June18,2027."
                self.assertEqual(str(master.ok_certificate_date_from_text(text, root)), "2027-06-18")
                self.assertIsNone(master.ok_certificate_date_from_text(text, root + " Chapter"))
                self.assertIsNone(master.ok_certificate_date_from_text(text.replace("June18","June38"),root))

    def test_duplicate_mailing_address_requires_exact_ein_name_box_city_state_zip(self):
        cases = json.loads(Path(os.environ["CC_OK_TEST_ROSTER"]).read_bytes()) if os.getenv("CC_OK_TEST_ROSTER") else [{"name":"Example Health","ein":"000000001"}]
        for org in cases:
            ein = org["ein"].replace("-","")
            detail = {"name":org["name"], "address":"PO BOX 926, SAMPLE CITY, CA, 93438, USA"}
            row = dict(fein=ein, name=org["name"], mailingaddress="P. O. BOX 926",
                       mailingcity="Sample City", mailingstate="CA", mailingzipcode="93438-1000")
            with self.subTest(ein=ein), patch.object(master,"identity_fetch") as get:
                for changes in ({}, {"name":"Different Entity"}, {"fein":"bad"}, {"mailingaddress":"PO BOX 9261"},
                                {"mailingaddress2":"Unit B"}, {"mailingcity":"Other"}, {"mailingzipcode":"93430"},
                                {"mailingstate":"NV"}):
                    get.return_value = json.dumps([dict(row, **changes)])
                    self.assertEqual(ok_first_pass.corroborated_mailing_address(master, {"ein":ein}, detail), not changes)

    def test_future_zero_page_trade_index_never_overrides_registration_action(self):
        ok = ok_first_pass.ok_verified_filing
        renewal = {"type":"Renewal Registration","date":"April 12, 2025","document":"123","pages":"4"}
        index = {"type":"Trade Name Report","date":"January 22, 2992","document":"124","pages":"0"}
        self.assertEqual(ok.certificate_document([index,renewal]), renewal)
        for rows in ([index], [dict(index,pages="1"),renewal], [dict(index,type="Notice of Cancellation"),renewal]):
            with self.assertRaises(ValueError):
                ok.certificate_document(rows)

    def test_competing_name_requires_independent_identity(self):
        roster = os.environ.get("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(roster).read_bytes()) if roster else [dict(name="Children's Hospital Medical Center", ein="31-0833936")]
        for case in cases:
            ein = case['ein'].replace('-', '')
            name = case['name']
            rival = dict(name="Different Legal Corporation", id="4300000000")
            scope = dict(name=name, ein=ein, alternate_names=[])
            detail = dict(name=name, address="3333 Burnet Avenue, Cincinnati, OH, 45229, USA")
            office = dict(ein=ein, name=name, address="3333 BURNET AVE", city="Cincinnati", state="OH", zipcode="45229-3026")
            with self.subTest(ein=ein), patch.dict(master.PUBLIC_PROFILE_CACHE,{ein:{'organization':office}}):
                def check(scope=scope,detail=detail):
                    return ok_first_pass.confirms_competing_name(master,scope,detail,[rival])
                self.assertTrue(check())
                for field,value in [('ein','bad'),('city','Oakland'),('zipcode','94612'),('address','3333 Burnet Ave STE 4'),
                                    ('name','Other Foundation'),('state','CA')]:
                    self.assertFalse(check(dict(scope,office=dict(office,**{field:value}))))
                for value in ['','Cincinnati, OH','PO Box 10, Cincinnati, OH 45229','3333 Burnet Ave, Cincinnati, OH 45228']:
                    self.assertFalse(check(detail=dict(detail,address=value)))
                for value in ['other'+ein,'00-0000000']:
                    self.assertFalse(check(detail=dict(detail,ein=value)))
                self.assertTrue(check(detail=dict(detail,address='',ein=ein)))
                self.assertFalse(check(dict(scope,alternate_names=[rival['name']]),dict(detail,ein=ein)))

    def test_completed_results_compare_every_plausible_filing_ein(self):
        import time
        roster = os.environ.get("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(roster).read_bytes()) if roster else [{"name":"Focus on the Family","ein":"95-3188150"}]
        for org in cases:
            ein = org["ein"].replace("-", "")
            scope = dict(kind="ok-first-pass-v1", id="1"*36, name=org["name"], ein=ein,
                issued=time.time(), alternate_names=[], terms=["one","two","three"], first_page_limit=3)
            receipts = [empty(term) for term in scope["terms"]]
            rows = [{"name":org["name"],"id":"4313920234"},{"name":org["name"],"id":"4300000001"}]
            receipts[-1].update(phase="rows",rows=rows)
            outcome = dict(phase="complete",receipts=receipts,inspect_candidates=True)
            with self.subTest(ein=ein), patch.object(search_history,"attach",side_effect=lambda record,result,**kw:result):
                claims = ok_first_pass.finish(master,scope,outcome)["filings"]
                self.assertEqual(len(claims),2)
                details = [dict(identifier=r["id"],url="https://business.sos.ok.gov/corp/charityDetail.aspx?id="+r["id"],
                         name=r["name"],ein="00-0000001") for r in claims]
                result = ok_first_pass.finish(master,scope,dict(outcome,candidate_details=details))
                self.assertEqual(result["status"],"Not Registered")
                self.assertIn("00-0000001",result["comments"])
                details[0]["ein"] = ein
                with patch.object(ok_first_pass.ok_verified_filing,"recover",return_value={"status":"Current"}) as recover:
                    self.assertEqual(ok_first_pass.finish(master,scope,dict(outcome,candidate_details=details))["status"],"Current")
                    self.assertEqual(recover.call_args.args[2]["identifier"],details[0]["identifier"])
                details[1]["ein"] = ein
                with self.assertRaises(ok_first_pass.FilingIdentityReview):
                    ok_first_pass.finish(master,scope,dict(outcome,candidate_details=details))
                with self.assertRaises(ok_first_pass.FilingIdentityReview):
                    ok_first_pass.finish(master,scope,dict(outcome,candidate_details=details[:1]))

    def test_national_filing_with_distinct_chapter_can_use_its_own_document(self):
        cases=json.loads(Path(os.environ["CC_OK_TEST_ROSTER"]).read_bytes()) if os.getenv("CC_OK_TEST_ROSTER") else [dict(name="National Example",ein="123456789")]
        for org in cases:
            name,ein=org["name"],org["ein"].replace("-","")
            scope=dict(kind="ok-first-pass-v1",name=name,ein=ein,id="fixture",terms=[name],alternate_names=[])
            rows=[dict(id="1234",name=name),dict(id="5678",name=name+" Oklahoma Chapter")]
            detail=dict(name=name,identifier="1234",url=ok_first_pass.ok_verified_filing.DETAIL_URL+"1234",rows=[{}])
            packet=dict(phase="detail",receipts=[dict(term=name,phase="rows",paged=False,assisted=False,rows=rows)],detail=detail)
            with self.subTest(ein=ein), patch.object(master,"registry_name_is_safe_for_org",return_value=True), patch.object(ok_first_pass,"confirms_competing_name",return_value=False), patch.object(ok_first_pass.ok_verified_filing,"filing_tax_id") as read, patch.object(ok_first_pass.ok_verified_filing,"recover",return_value={"status":"Current"}) as recover:
                read.return_value=(ein,"document 123 pages 2, 3")
                self.assertEqual(ok_first_pass.finish(master,scope,packet)["status"],"Current")
                read.return_value=("000000000","document 123")
                with self.assertRaises(ok_first_pass.FilingIdentityReview):
                    ok_first_pass.finish(master,scope,packet)
                read.side_effect=ok_first_pass.ok_verified_filing.CertificateUnavailable("HTTP 403")
                with self.assertRaises(ok_first_pass.FilingIdentityReview) as unavailable:
                    ok_first_pass.finish(master,scope,packet)
                self.assertEqual({c[0] for c in unavailable.exception.candidates},{"1234","5678"})
                self.assertIn("unavailable certificate",str(unavailable.exception))
                self.assertEqual(recover.call_count,1)

    def test_later_same_name_after_cancellation_and_competing_offices(self):
        sites = json.loads(Path(os.environ["CC_OK_TEST_ROSTER"]).read_bytes()) if os.getenv("CC_OK_TEST_ROSTER") else [{"name":"Example Fund","ein":"99-0000001"}]
        for org in sites:
            name, ein = org["name"], org["ein"].replace("-","")
            office = dict(name=name,ein=ein,address="101 Main St Ste 3",city="Boise",state="ID",zipcode="83709")
            scope = dict(kind="ok-first-pass-v1",id="1"*36,ein=ein,name=name,office=office,
                         first_page_limit=3,alternate_names=[],terms=[name])
            def filing(i, status, kind, when, **extra):
                return dict(name=name,identifier=i,url=ok_first_pass.ok_verified_filing.DETAIL_URL+i,status=status,
                            rows=[dict(document=i,type=kind,date=when,pages="1")],**extra)
            first=filing("101","Cancelled","Notice of Cancellation","March 01, 2024")
            other=filing("102","In Existence","Renewal Registration","March 01, 2025")
            rows=[dict(name=name,id=d["identifier"]) for d in (first,other)]
            outcome=dict(phase="competing-filings",inspect_candidates=True,
                         receipts=[dict(term=name,rows=rows,phase="rows",paged=False,assisted=False)])
            def select(a,b):
                return ok_first_pass.finish(master,scope,dict(outcome,candidate_details=[a,b]))
            with self.subTest(name=name), patch.object(ok_first_pass.ok_verified_filing,"filing_tax_id",return_value=(None,"")) as tax, \
                    patch.object(ok_first_pass.ok_verified_filing,"recover",return_value={"status":"Current"}) as recover:
                self.assertEqual(select(first,other)["status"],"Current")
                tax.assert_not_called()
                address="101 Main Street Ste 3, Boise, ID 83709"
                expired=filing("101","Expired","Renewal Registration","March 01, 2024",address=address)
                self.assertEqual(select(expired,dict(other,address=address))["status"],"Current")
                self.assertEqual(recover.call_args.args[2]["identifier"],"102")
                tax.assert_not_called()
                for change in [dict(address=address.replace("Ste 3","Ste 4")),dict(address="")]:
                    with self.assertRaises(ok_first_pass.FilingIdentityReview):
                        select(expired,dict(other,**change))
                with self.assertRaises(ok_first_pass.FilingIdentityReview):
                    select(dict(expired,status="In Existence"),dict(other,address=address))
                with self.assertRaises(ok_first_pass.FilingIdentityReview):
                    select(first,dict(other,rows=first["rows"]))

    def test_suffix_candidate_reuses_identity_guards(self):
        name="YWCA USA, Inc"
        identifier="4312591660"
        scope=dict(kind="ok-first-pass-v1",name=name,ein="131624103",terms=[name],alternate_names=["YWCA OF THE U.S.A. NATIONAL BOARD"])
        record=dict(id=identifier,name="YWCA USA")
        receipt=dict(term=name,phase="rows",paged=True,assisted=False,rows=[record,dict(id="4300600155",name="YWCA TULSA INC.")])
        packet=dict(phase="detail",receipts=[receipt],detail=dict(identifier=identifier,name="YWCA USA"))
        with patch("deployment.ok_verified_filing.recover",return_value={"verified":True}) as recover:
            self.assertTrue(ok_first_pass.finish(master,scope,packet)["verified"])
            self.assertEqual(recover.call_args.args[1]["verified_record_name"],"YWCA USA")
            for rival in ["YWCA USA INCORPORATED","YWCA OF THE U.S.A. NATIONAL BOARD"]:
                with self.assertRaises(ValueError):
                    ok_first_pass.finish(master,scope,dict(packet,receipts=[dict(receipt,rows=[record,dict(id="4300597359",name=rival)])]))
            with self.assertRaises(ValueError):
                ok_first_pass.finish(master,scope,dict(packet,detail=dict(identifier=identifier,name="YWCA TULSA INC.")))
            self.assertEqual(recover.call_count,1)

    def test_complete_empty_and_incomplete_searches(self):
        roster=os.environ.get("CC_OK_TEST_ROSTER")
        cases=json.loads(Path(roster).read_bytes()) if roster else [dict(name="Augustana College",ein="36-2167002")]
        with tempfile.TemporaryDirectory() as tmp, patch.object(master,"NY_CONNECTOR_SIGNING_KEY","k"*40):
            store=state_snapshots.SQLiteStore(Path(tmp)/"ok.db")
            for item in cases:
                with self.subTest(ein=item["ein"]):
                    start=ok_first_pass.start(master,dict(organization_name=item["name"],ein=item["ein"]),["qa","device-001"])
                    scope=master.identity_review_unpack(start["token"],"qa","device-001")
                    rows=[empty(t) for t in start["terms"]]
                    result=ok_first_pass.finish(master,scope,dict(phase="complete",receipts=rows),store=store)
                    self.assertEqual(result["status"],"Not Registered")
                    doc=search_history.loaded(result["search_history_url"].split("/")[2],store)[1]
                    self.assertEqual([r["query"]["name"] for r in doc["queries"]],start["terms"])
                    self.assertLessEqual(len(rows),3)
                    for override in (dict(paged=True),dict(assisted=True),dict(term="changed"),dict(phase="waiting"),
                                     dict(phase="rows",rows=[dict(name=item["name"],id="1234")])):
                        with self.assertRaises(ValueError):
                            ok_first_pass.finish(master,scope,dict(phase="complete",receipts=[dict(rows[0],**override),*rows[1:]]),store=store)
                    with self.assertRaises(ValueError):
                        ok_first_pass.finish(master,scope,dict(phase="complete",receipts=rows[:-1]),store=store)
                    with self.assertRaises(ValueError):
                        master.identity_review_unpack(start["token"],"another","device-001")

    def test_three_first_pages_with_candidates(self):
        roster = os.environ.get("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(roster).read_bytes()) if roster else [dict(name="Augustana College",ein="362166962")]
        with tempfile.TemporaryDirectory() as tmp, patch.object(master,"NY_CONNECTOR_SIGNING_KEY","k"*40):
            store = state_snapshots.SQLiteStore(Path(tmp)/"ok.db")
            for case in cases:
                name = case["name"]
                alias = "Qzv Distinctive Reviewed Alias"
                terms = [name, alias, "Second Distinctive Term"]
                with self.subTest(name=name), patch.object(master,"ok_search_plan",return_value=[
                        name,name.upper(),*terms[1:],"Unused Fourth Term"]):
                    start = ok_first_pass.start(master,dict(organization_name=name,ein=case["ein"],alternate_names=[alias]),["qa","device-001"])
                    self.assertEqual(start["terms"],terms)
                    scope = master.identity_review_unpack(start["token"],"qa","device-001")
                    rows = [dict(empty(t),phase="rows",paged=True,rows=[dict(name="Zzqv Unrelated Glassworks Ltd",id="7311")]) for t in terms]
                    packet = dict(phase="complete",receipts=rows)
                    result = ok_first_pass.finish(master,scope,packet,store=store)
                    self.assertEqual(result["status"],"Unable to Confirm")
                    self.assertFalse(result["success"])
                    self.assertEqual(result["reason_code"], "OK_SEARCH_RESULTS_INCOMPLETE")
                    doc = search_history.loaded(result["search_history_url"].split("/")[2],store)[1]
                    self.assertEqual([r["returned_rows"] for r in doc["queries"]],[1,1,1])
                    for size in (1, 2):
                        shorter = dict(scope, terms=terms[:size])
                        completed = dict(packet, receipts=rows[:size])
                        result = ok_first_pass.finish(master, shorter, completed, store=store)
                        self.assertEqual(result["reason_code"], "OK_SEARCH_RESULTS_INCOMPLETE")
                        doc = search_history.loaded(result["search_history_url"].split("/")[2], store)[1]
                        self.assertEqual(len(doc["queries"]), size)
                        plausible = dict(rows[0], rows=[dict(id="1234", name=name)])
                        candidate_packet = dict(completed, receipts=[plausible, *rows[1:size]], inspect_candidates=True)
                        self.assertEqual(ok_first_pass.finish(master, shorter, candidate_packet)["filings"],
                                         [dict(id="1234", name=name)])
                    for invalid in [dict(packet,phase="source-unavailable"),dict(packet,receipts=rows[:2]),
                                    dict(packet,receipts=[*rows[:2],dict(rows[2],assisted=True)])]:
                        with self.assertRaises(ValueError):
                            ok_first_pass.finish(master,scope,invalid,store=store)
                    with self.assertRaises(ValueError):
                        ok_first_pass.finish(master,dict(scope,first_page_limit=None),packet,store=store)
                    rows[-1]["rows"] = [dict(name=alias,id="7312")]
                    with self.assertRaisesRegex(ValueError,"7312"):
                        ok_first_pass.finish(master,scope,packet,store=store)

    def test_exact_paged_match_still_requires_verified_certificate(self):
        from testing.test_ok_verified_filing import case, certificate
        from deployment.ok_verified_filing import recover
        from time import time
        name="Northeast Hospital Corporation"
        scope,detail=case(name,"04-2121317")
        scope.update(kind="ok-first-pass-v1", issued=time(), terms=[name], alternate_names=[])
        first=dict(term=name,phase="rows",paged=True,assisted=False,
                   rows=[dict(name=name,id=detail["identifier"]),dict(name="Northeast Soccer",id="123456")])
        packet=dict(phase="detail", receipts=[first], detail=detail)
        with tempfile.TemporaryDirectory() as tmp:
            store=state_snapshots.SQLiteStore(Path(tmp)/"source.db")
            def resolve(master, selected, row, **kw):
                return recover(master,selected,row,fetch=lambda _:certificate(name),**kw)
            with patch("deployment.ok_verified_filing.recover",side_effect=resolve):
                result=ok_first_pass.finish(master, scope, packet,store=store)
                self.assertEqual(result["status"],"Delinquent")
                self.assertEqual(result["reason_code"],"OK_VERIFIED_CERTIFICATE")
                self.assertTrue(result["evidence_url"])
                first["rows"].append(dict(name=name,id="456"))
                with self.assertRaises(ValueError):
                    ok_first_pass.finish(master, scope, packet,store=store)

    def test_standard_staging_uses_installed_connector_on_ordinary_url(self):
        source=(Path(master.__file__).parent/"web-staging"/"optimized-workflows.js").read_text(encoding="utf-8")
        with patch("deployment.performance_lab.trial_identity",return_value={"permanent_staging":True}):
            staged=final_four_asset("optimized-workflows.js",source)
        self.assertIn("ok_firstpass:true",staged)
        self.assertNotIn("get('ok_firstpass')",staged)
        self.assertIn("ccOkFirstPass==='1'",staged)
        with patch("deployment.performance_lab.trial_identity",return_value=None):
            self.assertEqual(source,final_four_asset("optimized-workflows.js",source))
