"""Never turn unfinished, provenance-bound Oklahoma result pages into a negative."""
import copy
import json
from pathlib import Path
import tempfile
import time
import unittest

import registry_snapshot_server as master
from deployment import ok_first_pass as ok, search_history, state_snapshots


class PaginationCompleteness(unittest.TestCase):
    def test_original_paginated_searches_remain_inconclusive_with_history(self):
        cases = json.loads((Path(__file__).parent / 'fixtures/ok-pagination-20261227/source-cases.json').read_bytes())
        self.assertEqual(len({c['organization']['ein'] for c in cases}), 4)
        with tempfile.TemporaryDirectory() as tmp:
            store = state_snapshots.SQLiteStore(Path(tmp) / 'source.db')
            for case in cases:
                with self.subTest(ein=case['organization']['ein']):
                    original = copy.deepcopy(case['outcome'])
                    scope = dict(case['scope'], issued=time.time())
                    result = ok.finish(master, scope, case['outcome'], store=store)
                    self.assertEqual(result['status'], 'Unable to Confirm')
                    self.assertFalse(result['success'])
                    self.assertEqual(result['reason_code'], 'OK_SEARCH_RESULTS_INCOMPLETE')
                    self.assertNotIn('identity_review', result)
                    self.assertNotIn('computed_due_date', result)
                    self.assertIn('additional result pages', result['comments'])
                    self.assertTrue(result.get('search_history_url'))
                    history = search_history.loaded(result['search_history_url'].split('/')[2], store)[1]
                    self.assertTrue(history['incomplete_search'])
                    self.assertTrue(all('First page read' in r['outcome'] for r in history['queries'] if r.get('returned_rows') == 15))
                    self.assertEqual(case['outcome'], original)

    def test_completed_empty_search_still_supports_a_negative(self):
        # Supplemental synthetic control, never counted as source-backed coverage.
        scope = dict(kind='ok-first-pass-v1', id='synthetic-empty-control', name='Example Charity',
                     ein='123456789', terms=['Example Charity'], alternate_names=[], issued=time.time())
        outcome = dict(phase='complete', receipts=[dict(term='Example Charity', phase='empty',
                       rows=[], paged=False, assisted=False)])
        result = ok.finish(master, scope, outcome)
        self.assertEqual(result['status'], 'Not Registered')
        self.assertTrue(result['success'])


if __name__ == '__main__':
    unittest.main()
