import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass as ok


class OklahomaOffice(unittest.TestCase):
    def test_legal_name_and_complete_office_bound_to_entered_ein(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(roster).read_bytes()) if roster else [{"name":"Example Foundation","ein":"123456789"}]
        for org in cases:
            name = org["name"]
            ein = org["ein"].replace("-", "")
            scope = dict(name="New Legal Name", alternate_names=[name], ein=ein)
            detail = dict(name=name, address="210 Baker Street Suite 5, Denver, CO 80201, USA")
            row = dict(ein=ein, names=[name], address_role="organization", street="210 Baker St Ste 5",
                       city="Denver", state="CO", postal_code="80201")
            def confirmed(candidate, record):
                with patch.object(master, "identity_cached_source_result", return_value={"organization_records":[record]}):
                    return ok.matching_filing_office(master, scope, candidate, time.monotonic()+2)
            with self.subTest(ein=ein):
                self.assertTrue(confirmed(detail, row))
                for diff in [dict(ein="000000000"), dict(names=[name+" International"]), dict(city="Boulder"),
                             dict(postal_code="80202"), dict(street="210 Baker St Ste 6"), dict(address_role="agent")]:
                    self.assertFalse(confirmed(detail, dict(row, **diff)))
                self.assertFalse(confirmed(dict(detail, ein="000000000"), row))
