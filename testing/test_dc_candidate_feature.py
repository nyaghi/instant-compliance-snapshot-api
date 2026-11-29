import unittest
import time
from datetime import date
from unittest.mock import Mock
from urllib.parse import urlencode

from deployment.dc_candidate_feature import SOURCE, capture_feature, retained_feature


class CandidateEvidenceTests(unittest.TestCase):
    def setUp(self):
        license_id = '400222000011'
        self.raw = dict(OBJECTID=26982752, CUSTOMERNUMBER=license_id,
                        ENTITYNAME='University of Georgia', LICENSESTATUS='Cancelled',
                        BUSINESSACTIVITY='Charitable Solicitation', LICENSEENDDATE=1696046400000)
        self.row = dict(identifier=license_id, name='University of Georgia', raw_status='Cancelled',
                        expiration=date(2023, 9, 30), license_category='Charitable Solicitation',
                        url=SOURCE+'/query?'+urlencode(dict(where="CUSTOMERNUMBER='"+license_id+"'",
                                                           outFields='*', returnGeometry='false', f='pjson')))
        self.hint = dict(complete=True, row_count=1, raw_rows=[self.raw])

    def test_requires_one_original_record_from_completed_search(self):
        self.assertIsNotNone(retained_feature(self.row, self.hint))
        for key, value in [('complete', False), ('row_count', 2), ('raw_rows', [])]:
            self.assertIsNone(retained_feature(self.row, {**self.hint, key: value}))
        duplicate = dict(complete=True, row_count=2, raw_rows=[self.raw, self.raw])
        self.assertIsNone(retained_feature(self.row, duplicate))
        self.assertIsNone(retained_feature({**self.row, 'expiration': date(2024, 9, 30)}, self.hint))

    def test_changed_source_during_capture_fails_closed(self):
        feature = retained_feature(self.row, self.hint)
        url, fields = feature
        for key in fields:
            page = Mock()
            page.url = url
            page.goto.return_value.status = 200
            page.evaluate.side_effect = [fields, {**fields, key: 'changed'}]
            self.assertIsNone(capture_feature(page, feature, time.monotonic()+2))
