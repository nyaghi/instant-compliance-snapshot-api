import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from deployment.nd_browser import clean, SOURCE
from testing.nd_replay_helpers import cc


def exercise(name, ein, found):
    org = cc.checker.Organization(name, ein)
    calls = []
    def collect(q):
        calls.append(q)
        if q["operation"] == "detail":
            payload = dict(name=name, identifier=q["identifier"], fields={"Status":"Active", "AR Due Date":"9/1/2027"})
        else:
            rows = [dict(name=name, identifier="0000123456", raw_status="Active")] if found else []
            payload = dict(term=q["name"], contains=True, active_only=False,
                           empty_term=q["name"], rows=rows, total=len(rows))
        return clean(dict(query=q, complete=True, source_url=SOURCE, **payload),q)
    result = cc.search_nd_completed(None, org, browser_evidence=collect)
    assert result.success, result.source_note
    assert result.status == ("Active" if found else cc.checker.STATUS_NOT_REGISTERED), result
    if found:
        assert result.matched_registry_identifier == "0000123456"
        assert any(q["operation"] == "detail" for q in calls)
    else:
        assert len(calls) == len({q["name"] for q in calls})
    return calls


class FirstStopConnector(unittest.TestCase):
    def test_firststop_availability_requires_an_observed_initial_search_page(self):
        path = os.getenv("CC_ND_TEST_ROSTER")
        roster = json.loads(Path(path).read_text("utf-8-sig")) if path else [{"name":"National FFA Foundation", "ein":"546044662"}]
        for org in roster:
            query = dict(state="ND", operation="search", name=org["name"])
            record = dict(state="ND", organization_name=org["name"], ein=org["ein"], issued=time.time(),
                          completed=[], pending=dict(query=query), alternate_names=[])
            for code, operation, expected in [
                ("NY_CONNECTOR_ND_FORM_UNAVAILABLE", "search", "Site Not Reachable"),
                ("NY_CONNECTOR_ND_FORM_UNAVAILABLE", "detail", "Unable to Confirm"),
                ("NY_CONNECTOR_ND_SEARCH_UNAVAILABLE", "search", "Site Not Reachable"),
                ("NY_CONNECTOR_TAB_READY_TIMEOUT", "search", "Unable to Confirm"),
                ("NY_CONNECTOR_UNAVAILABLE", "search", "Unable to Confirm"),
            ]:
                query["operation"] = operation
                with self.subTest(ein=org["ein"], code=code, operation=operation), patch.object(cc, "trial_identity", return_value=True):
                    row = cc.final_four_connector_failure(record, code)
                    self.assertEqual(row["status"], expected)
                    self.assertEqual(bool(row.get("source_availability")), expected == "Site Not Reachable")
                    if expected == "Site Not Reachable":
                        self.assertIn("FirstStop", row["comments"])

    def test_long_names_preserve_identity_and_report_the_entered_terms(self):
        name='American Institutes for Research in the Behavioral Sciences'
        for positive in (True,False):
            calls=exercise(name,'53-0196578',positive)
            terms=[q['name'] for q in calls if q['operation']=='search']
            self.assertEqual(terms[0],name[:49].rstrip())
            self.assertTrue(all(len(t)<=49 for t in terms))
            self.assertEqual(len(terms),len(set(t.casefold() for t in terms)))
            if positive:self.assertEqual(calls[-1]['name'],name)

    def test_existing_matcher_and_empty_search(self):
        for found in (True,False):
            exercise("Your Hometown Heroes", "88-2672191", found)

    def test_incomplete_page_is_never_a_negative(self):
        q=dict(state="ND", name="Marist University", operation="search")
        valid=dict(query=q, source_url=SOURCE, complete=True, rows=[], total=0, term=q["name"],
                   contains=True, active_only=False, empty_term=q["name"])
        for change in (dict(total=1),dict(empty_term="Another charity"),dict(contains=False),
                       dict(active_only=True),dict(complete=False),dict(source_url=SOURCE+"/other"),
                       dict(term="Another search"),dict(total=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                clean({**valid, **change},q)

    def test_signed_search_continues(self):
        org=cc.checker.Organization("Your Hometown Heroes", "88-2672191")
        def pending(q):
            raise cc.NYConnectorQueryNeeded(q)
        with self.assertRaises(cc.NYConnectorQueryNeeded):
            cc.search_nd_completed(None,org,browser_evidence=pending)
