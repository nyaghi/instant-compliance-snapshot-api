import copy
import time
import unittest
from datetime import date
from unittest.mock import patch

import registry_snapshot_server as cc
from deployment.state_snapshots import matching_reference


def registered_alias_case(name, ein):
    row = dict(name=name, identifier="100009216", raw_status="Current - Registered")
    query = dict(state="MS", operation="search", name=name)
    search = dict(query=query, evidence=dict(query=query, complete=True, total=1, rows=[row]))
    return dict(state="MS", organization_name=f"Registry display (known as {name})", ein=ein,
                alternate_names=[name], issued=time.time(), completed=[search],
                pending=dict(query_id="detail", query=dict(state="MS", operation="detail", identifier=row["identifier"])))


def application_collision(name, ein):
    prefix = "https://www.sosnc.gov/online_services/search/charities_profile/"
    cards = [
        {"CSL Type": "In-Process", "CSL Legal Name": "Kids In Need of Defense", "License": "",
         "profile_url": prefix+"20493786"},
        {"CSL Type": "Charitable Organization", "CSL Legal Name": name,
         "License": "SL007654", "profile_url": prefix+"10063460"},
    ]
    return dict(state="NC", mode="standard", recovery_protocol="nc-fresh-search-v1",
                organization_name=name, ein=ein, expires=time.time()+60, alternate_names=[name],
                completed=[dict(query=dict(state="NC", operation="search", name="kids need", search_mode="ALL_WORDS"),
                                evidence=dict(rows=cards, complete=True))],
                pending=dict(query_id="detail", query=dict(state="NC", operation="detail",
                             identifier="NCAPP-20493786", url=cards[0]["profile_url"])))


class DecemberRegistryRepairs(unittest.TestCase):
    def test_ny_terms(self):
        with patch.object(cc, "known_names_for_ein", return_value=["HONOR FLIGHT INC", "HONOR FLIGHT NETWORK"]):
            terms = cc.ny_registry_names("Honor Flight, Inc. (Honor Flight Network)", "202751460")
        self.assertEqual(terms[:2], ["Honor Flight, Inc.", "Honor Flight Network"])
        self.assertFalse(any("(" in term for term in terms))
        self.assertLessEqual(len(terms), 4)
        self.assertEqual(cc.ny_name_search_term("Museum (The)"), "The Museum")

    def test_ms_detail_and_matching_grid(self):
        record = registered_alias_case("Project Linus", "841362696")
        fail = dict(reason="NY_CONNECTOR_MS_DETAIL_UNAVAILABLE", query_id="detail")
        result = cc.ms_duplicate_exempt_detail_fallback(record, fail)
        self.assertEqual(result["status"], "Current")
        self.assertIn("expiration date could not be verified", result["comments"])
        grid = dict(ein=record["ein"], state="MS", identifier="100009216", operation="search", record_name="Project Linus")
        self.assertIs(matching_reference(result, [grid, {**grid, "identifier":"100009217"}]), grid)
        for key, value in [("alternate_names", []), ("organization_name", "Some other charity")]:
            self.assertIsNone(cc.ms_duplicate_exempt_detail_fallback({**record, key:value}, fail))
        self.assertIsNone(cc.ms_duplicate_exempt_detail_fallback(record, {**fail, "query_id":"old"}))
        for field, value in [("raw_status","Withdrawn"), ("identifier","100000000"), ("name","Project Linus Chapter")]:
            changed = copy.deepcopy(record)
            changed["completed"][0]["evidence"]["rows"][0][field] = value
            self.assertIsNone(cc.ms_duplicate_exempt_detail_fallback(changed, fail))

    def test_nc_refines_only_unrelated_application(self):
        record = application_collision("Kids In Need Foundation", "821078462")
        fail = dict(reason="NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR", query_id="detail")
        for key, value in [("query_id","old"), ("reason","NY_CONNECTOR_NC_VERIFICATION_PENDING")]:
            self.assertFalse(cc.nc_specific_name_recovery(copy.deepcopy(record), {**fail,key:value}, time.time()))
        for cards in ([], [record["completed"][0]["evidence"]["rows"][0]]):
            changed = copy.deepcopy(record)
            changed["completed"][0]["evidence"]["rows"] = cards
            self.assertFalse(cc.nc_specific_name_recovery(changed, fail, time.time()))
        self.assertFalse(cc.nc_specific_name_recovery({**record,"alternate_names":["Kids In Need of Defense"]}, fail,time.time()))
        self.assertTrue(cc.nc_specific_name_recovery(record, fail, time.time()))
        self.assertEqual(record["nc_specific_name_recovery"]["expected_license"], "SL007654")
        self.assertFalse(cc.nc_specific_name_recovery(record, fail, time.time()))

    def test_nc_signed_replay_reaches_the_issued_profile(self):
        from testing.test_nc_specific_fallback import SpecificFallback
        case = SpecificFallback()
        case.setUp()
        self.addCleanup(case.doCleanups)
        name, ein = "Kids In Need Foundation", "82-1078462"
        record = application_collision(name, ein)
        application, issued = record["completed"][0]["evidence"]["rows"]
        application.update(Status="In-Process", display_name=application["CSL Legal Name"], **{"Expiration Date":""})
        issued.update(Status="Expired License", display_name=name,
                     **{"Expiration Date":"5/15/2026","Extension End Date":"11/15/2026"})
        case.t.orgs["NC"] = cc.checker.Organization(name,ein)
        with case.contexts(name), patch.object(cc,"date",date), patch.object(cc,"nc_covering_query_plan",
                return_value=([name],{},{name:"kids need"},[])):
            _, first=case.start()
            broad=dict(state="NC",query=first["query"],complete=True,verification_pending=False,
                       total=2,rows=[application,issued],search_mode="ALL_WORDS")
            code, blocked=case.t.advance(first,evidence=broad)
            self.assertIn("query",blocked,(code,blocked.get("error"),blocked.get("result",{}).get("source_note"),first["query"]))
            self.assertEqual(blocked["query"]["identifier"], "NCAPP-20493786")
            _, narrow=case.t.request(dict(action="fail",check_token=blocked["check_token"],
                query_id=blocked["query_id"],reason="NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR"))
            self.assertEqual(narrow["query"],dict(state="NC",operation="search",name=name))
            self.assertEqual(case.unpack(narrow)["expires"],case.unpack(first)["expires"])
            out=dict(name=name,ein=ein,evidence={**broad,"rows":[issued],"total":1})
            final,queries=case.complete(narrow,out)
            self.assertEqual(final["result"]["matched_registry_identifier"],"SL007654")
            self.assertTrue(any(q.get("url")==issued["profile_url"] for q in queries))
            self.assertIn("different application",final["result"]["source_note"])
