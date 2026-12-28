"""The source's Retired standing must survive the shared status explanation."""
import copy
import json
from pathlib import Path
import unittest
import registry_snapshot_server as master


class RetiredSourceComment(unittest.TestCase):
    def test_four_independent_retired_records_quote_the_observed_standing(self):
        cases = json.loads((Path(__file__).parent / 'fixtures/nj-retired-comment-20261227/source-cases.json').read_bytes())
        self.assertEqual(len({c['organization']['ein'] for c in cases}), 4)
        for case in cases:
            with self.subTest(ein=case['organization']['ein']):
                result = master.checker.StateResult(case['organization']['name'], case['organization']['ein'],
                    'NJ', 'Closed / Withdrawn / Canceled', case['source_url'])
                result.raw_status_text = case['fields']['crsm_filestanding']
                result.success = True
                before = copy.deepcopy(vars(result))
                comment = master.comments_for_result(result, '', result.status)
                self.assertIn('"Retired"', comment)
                self.assertNotIn('does not include the specific state status', comment)
                self.assertEqual(vars(result), before)

    def test_word_boundary_does_not_treat_other_text_as_a_retired_standing(self):
        self.assertEqual(master.comment_registry_status('Retired', 'Closed / Withdrawn / Canceled'), 'Retired')
        self.assertEqual(master.comment_registry_status('unretired', 'Closed / Withdrawn / Canceled'), '')


if __name__ == '__main__':
    unittest.main()
