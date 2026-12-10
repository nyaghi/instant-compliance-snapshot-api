import json,os,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import alias_ownership,ok_first_pass as ok,source_availability as av

class DecemberRegistryRecovery(unittest.TestCase):
    def test_archived_identities_with_controlled_source_conditions(self):
        roster = os.environ.get('CC_OK_TEST_ROSTER')
        cases = json.loads(Path(roster).read_bytes()) if roster else [dict(name='Turtle Survival Alliance',ein='20-0785702')]
        if roster:
            self.assertGreaterEqual(len({c['ein'] for c in cases}),150)
        for c in cases:
            with self.subTest(ein=c['ein']):
                ein=c['ein'].replace('-','')
                name=c['name']
                # Preserve the identity under test while ensuring the parent/affiliate branch is exercised.
                base=name + ' Habitat Research'
                legal=base + ' Foundation'
                org=SimpleNamespace(organization_name=base,ein=ein)
                row=dict(name=legal,street='5900 Core Rd Ste 504',region='SC',postal_code='29406')
                co=dict(name=legal,fein=c['ein'],principaladdress='5900 Core Road, Suite 504',
                        principalstate='SC',principalzipcode='29406',source_url='test:co')
                html='<span id="MainContent_lblCharity_Contact_Address1">5900 Core Road Suite 504</span><span id="MainContent_lblCharity_Contact_Address2">Charleston, SC 29406</span>'
                token=m.REVIEWED_NAME_CONTEXT.set({ein:[legal]})
                try:
                    for rows,expected in [([co],True),([],False),([dict(co,fein='99-9999999')],False),
                        ([co,dict(co,fein='99-9999999')],False),([dict(co,principaladdress='5900 Core Road Suite 508')],False),
                        ([dict(co,name=base)],False)]:
                        with patch.object(alias_ownership,'records',return_value=rows):
                            self.assertEqual(bool(m.foundation_office_identity(org,row,time.monotonic()+1)),expected)
                            self.assertEqual(bool(m.sc_foundation_office_identity(org,legal,html,time.monotonic()+1)),expected)
                    with patch.object(alias_ownership, "records", side_effect=[TimeoutError("TLS handshake"), [co]]) as fetch:
                        self.assertTrue(m.sc_foundation_office_identity(org, legal, html, time.monotonic()+12))
                        self.assertEqual([call.kwargs["request_timeout"] for call in fetch.call_args_list], [5, 4])
                        self.assertEqual(fetch.call_args_list[0].args[2], fetch.call_args_list[1].args[2])
                    with patch.object(alias_ownership, "records", side_effect=[TimeoutError("TLS handshake"), [dict(co, fein="99-9999999")]]):
                        self.assertFalse(m.sc_foundation_office_identity(org, legal, html, time.monotonic()+12))
                    for last, expected in (([co], True), ([dict(co, fein="99-9999999")], False), ([], False)):
                        with patch.object(alias_ownership, "records", side_effect=[TimeoutError(), last]) as fetch:
                            self.assertEqual(bool(m.foundation_office_identity(org,row,time.monotonic()+12)), expected)
                            self.assertEqual([call.kwargs["request_timeout"] for call in fetch.call_args_list], [5,4])
                            self.assertEqual(fetch.call_args_list[0].args[2], fetch.call_args_list[1].args[2])
                    with patch.object(alias_ownership, "records", side_effect=TimeoutError()) as fetch:
                        self.assertFalse(m.foundation_office_identity(org,row,time.monotonic()+0.5))
                        self.assertEqual(fetch.call_count,1)
                finally:m.REVIEWED_NAME_CONTEXT.reset(token)
                denied=dict(state='MS',status='Site Not Reachable',organization_name=name,ein=ein,success=False,
                           reason_code='MS_SEARCH_ACCESS_DENIED',status_reason='NY_CONNECTOR_MS_SEARCH_DENIED')
                self.assertEqual(av.apply(denied.copy())['source_availability']['kind'],'source_error')
                for change in [dict(state='NC'),dict(confirmation_required=True),dict(reason_code='MS_SEARCH_INTERRUPTED'),dict(success=True)]:
                    self.assertIsNone(av.classify(dict(denied,**change)))
                scope=dict(kind='ok-first-pass-v1',name=name,ein=ein,terms=['first','second','third'],alternate_names=[],first_page_limit=3)
                rows=[dict(id='4310000001',name=name),dict(id='4310000002',name=name)]
                receipt=dict(term='first',rows=rows,phase='rows',paged=False,assisted=False)
                packet=dict(phase='competing-filings',receipts=[receipt],inspect_candidates=True)
                self.assertEqual(len(ok.finish(m,scope,packet)['filings']),2)
                def detail(row,status,year):
                    return dict(identifier=row['id'],name=name,ein=ein,status=status,url=ok.ok_verified_filing.DETAIL_URL+row['id'],
                                rows=[dict(type='Renewal Registration',date='January 02, '+str(year),document='123',pages='1')])
                older=detail(rows[0],'Expired',2022); newer=detail(rows[1],'Active',2023)
                with patch.object(ok.ok_verified_filing,'recover',return_value={'success':True}) as recover:
                    self.assertTrue(ok.finish(m,scope,dict(packet,candidate_details=[older,newer]))['success'])
                    self.assertEqual(recover.call_args.args[2]['identifier'],newer['identifier'])
                canceled=dict(older,ein="",rows=[dict(older["rows"][0],type="Notice of Cancellation")])
                with patch.object(ok.ok_verified_filing,"recover",return_value={"success":True}) as recover:
                    self.assertTrue(ok.finish(m,scope,dict(packet,candidate_details=[canceled,newer]))["success"])
                    self.assertEqual(recover.call_args.args[2]["identifier"],newer["identifier"])
                for rival,active in [(canceled,dict(newer,ein="99-9999999")),
                                     (dict(canceled,rows=[dict(canceled["rows"][0],date="January 02, 2024")]),newer)]:
                    with self.assertRaises(ok.FilingIdentityReview):
                        ok.finish(m,scope,dict(packet,candidate_details=[rival,active]))
                for pair in [[dict(older,status='Active'),newer],[detail(rows[0],'Expired',2023),newer],
                             [dict(older,ein='99-9999999'),dict(newer,ein='99-9999999')]]:
                    with self.assertRaises(ok.FilingIdentityReview):ok.finish(m,scope,dict(packet,candidate_details=pair))
    def test_reviewed_filer_name_in_each_affected_collector(self):
        from deployment.corroborated_identity import filed_foundation_name
        name="Turtle Survival Alliance"; legal="The Turtle Survival Alliance Foundation"
        roster=os.getenv("CC_OK_TEST_ROSTER")
        cases=json.loads(Path(roster).read_bytes()) if roster else [dict(name="Different Charity",ein="12-1234567")]
        for c in [*cases,dict(name=name,ein="20-0785702")]:
            ein=c["ein"].replace("-",""); expected=ein=="200785702"
            self.assertEqual(bool(filed_foundation_name(ein,name,legal)),expected)
            org=SimpleNamespace(organization_name=name,ein=ein)
            candidate=dict(name="Turtle Survival Alliance Foundation (The)")
            self.assertEqual(m.ar_candidate_identity(candidate,name,[legal],ein)=="accept",expected)
            self.assertEqual(m.ar_candidate_identity(dict(candidate,ein="00-0000001"),name,[legal],ein),"reject")
            ct=SimpleNamespace(matched_registry_name=legal,matched_registry_identifier="CHR.0066751",
                               status="Current",source_url="test:ct",raw_status_text="PUBLIC CHARITY",success=True)
            with patch.object(m,"first_date_near_label",return_value=None):
                row=m.ct_shortened_identity_review(org,ct,"Credential CHR.0066751 Address test")
            self.assertEqual(row.success,expected)
            wi=dict(registry_name=name,license_number="27756-800",location="CROSS, SC",
                    detail_href="/ice/berg/Registration/CredSummaryDetails.aspx?chid=950876&h=1062169709")
            detail=f"Name: {legal} Credential Type: CHARITABLE ORGANIZATION (800) Credential Number: 27756-800 Location: CROSS, SC Status Active Other Names: {name}"
            with patch.object(m,"wi_live_candidate_name_is_safe",return_value=False):
                selected=m.wi_verify_candidate_identity(wi,[legal],name,ein,detail)
            self.assertEqual(not selected["identity_conflict"],expected)
    def test_reviewed_oklahoma_identity_is_bound_to_current_document_and_filing(self):
        import hashlib
        cases=json.loads(Path(os.environ['CC_OK_TEST_ROSTER']).read_bytes()) if os.getenv('CC_OK_TEST_ROSTER') else [dict(name='Example',ein='12-3456789')]
        for case in cases:
            packet=dict(identifier="4310000001",name=case["name"])
            raw=case["ein"].encode()
            key=(packet["identifier"],"334455",case["name"].strip().casefold())
            with patch.dict(ok.ok_verified_filing._REVIEWED_FILING_IDENTITIES,{key:(hashlib.sha256(raw).hexdigest(),case["ein"],"test filing")}):
                verify=ok.ok_verified_filing.reviewed_filing_identity
                self.assertEqual(verify(packet,"334455",raw)[0],case["ein"])
                self.assertIsNone(verify(packet,"334455",raw+b"changed"))
                self.assertIsNone(verify(packet,"334456",raw))
                self.assertIsNone(verify(dict(packet,identifier="4310000002"),"334455",raw))
                self.assertIsNone(verify(dict(packet,name=case["name"]+" Chapter"),"334455",raw))

    def test_second_wisconsin_check_keeps_only_proven_same_credential_alias(self):
        cases=json.loads(Path(os.environ['CC_OK_TEST_ROSTER']).read_bytes()) if os.getenv('CC_OK_TEST_ROSTER') else [dict(name='Example')]
        for case in cases:
            name=case["name"]
            candidate={"license_number":"27756-800","primary_registry_name":"Example Foundation","identity_conflict":False,
                       "verified_filing_alias":("27756-800",m.complete_name_identity_key(name))}
            with patch.object(m,"wi_http_detail_text",return_value="") as fetch:
                self.assertIs(m.wi_confirm_same_credential_alias(candidate,name),candidate)
                fetch.assert_not_called()
                self.assertTrue(m.wi_confirm_same_credential_alias(dict(candidate,license_number="23039-800"),name)["identity_conflict"])
                self.assertTrue(m.wi_confirm_same_credential_alias(dict(candidate),name+" Chapter")["identity_conflict"])

    def test_wisconsin_only_visible_credential_fields_reach_parser(self):
        import io
        cases=json.loads(Path(os.environ['CC_OK_TEST_ROSTER']).read_bytes()) if os.getenv('CC_OK_TEST_ROSTER') else [dict(name='Example',ein='00-0000001')]
        for c in cases:
            raw=f"<p>Other Names: {c['name']}</p><script>Other Names: Other Entity</script><style>Other Names: Hidden</style>"
            with patch.object(m.urllib.request,'urlopen',return_value=io.BytesIO(raw.encode())):
                self.assertEqual(m.wi_http_detail_text('/ice/berg/Registration/CredSummaryDetails.aspx?chid=950876'),f"Other Names: {c['name']}")
