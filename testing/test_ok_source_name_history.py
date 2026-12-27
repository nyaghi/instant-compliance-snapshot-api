"""Bind real Oklahoma former-name rows to the same filing's legal history."""
import copy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass as ok

FIXTURES = Path(__file__).parent / 'fixtures/ok-primary-former-name-20261227'


class SourceLegalHistory(unittest.TestCase):
    def test_three_independent_original_name_histories_and_rejections(self):
        cases = json.loads((FIXTURES / 'source-cases.json').read_bytes())
        self.assertEqual(len({c['detail']['identifier'] for c in cases}), 3)
        for case in cases:
            detail = case['detail']
            former = next(r for r in case['rows'] if r['id'] == detail['identifier']
                          and r['legalNameStatus'] == 'legal former')
            with self.subTest(case=case['slug']):
                self.assertTrue(ok.verified_former_name(former, detail))
                for changes in ({'identifier': '999'}, {'url': 'https://example.org/record'},
                                {'name': detail['name'] + ' unrelated'}, {'name_history': []},
                                {'name_history': [r for r in detail['name_history'] if r['status'] != 'Former']},
                                {'name_history': detail['name_history'] + [dict(name='Unrelated', type='Legal', status='In use', date='January 1, 2020')]}):
                    self.assertFalse(ok.verified_former_name(former, dict(detail, **changes)))
                self.assertFalse(ok.verified_former_name(dict(former, legalNameStatus='legal inactive'), detail))

    def test_reported_primary_path_keeps_current_name_for_certificate_and_discloses_former(self):
        case = json.loads((FIXTURES / 'source-cases.json').read_bytes())[0]
        scope = dict(kind='ok-first-pass-v1', name='Mental Health America Inc.', ein=case['ein'],
                     terms=[case['term']], alternate_names=['NATIONAL MENTAL HEALTH ASSOCIATION, INC'], first_page_limit=3)
        outcome = dict(phase='detail', detail=case['detail'], receipts=[dict(term=case['term'],
            phase='rows', paged=case['paged'], assisted=False, rows=case['rows'])])
        with patch.object(ok.ok_verified_filing, 'recover', return_value=dict(status='Unable to Confirm')) as recover:
            result = ok.finish(master, scope, outcome)
        self.assertEqual(recover.call_args.args[1]['verified_record_name'], case['detail']['name'])
        self.assertIn('former legal name on this same filing', result['comments'])
        with patch.object(ok.ok_verified_filing, 'recover') as forbidden:
            with self.assertRaises(ok.FilingIdentityReview) as unconfirmed:
                ok.finish(master, dict(scope, alternate_names=[]), outcome)
            self.assertEqual(unconfirmed.exception.candidates[0][1], case['detail']['name'])
            forbidden.assert_not_called()
        for changes in ({'ein':'999999999'}, {'name_history': []}):
            invalid = copy.deepcopy(outcome)
            invalid['detail'].update(changes)
            with self.subTest(changes=changes), patch.object(ok.ok_verified_filing, 'recover') as forbidden:
                with self.assertRaises((ValueError, ok.FilingIdentityReview)):
                    ok.finish(master, scope, invalid)
                forbidden.assert_not_called()

    def test_complete_candidate_path_requests_former_then_keeps_current_identity_unconfirmed(self):
        case = json.loads((FIXTURES / 'source-cases.json').read_bytes())[0]
        scope = dict(kind='ok-first-pass-v1', name='Mental Health America Inc.', ein=case['ein'],
                     terms=[case['term']], alternate_names=[], first_page_limit=3)
        outcome = dict(phase='complete', inspect_candidates=True, receipts=[dict(term=case['term'],
            phase='rows', paged=case['paged'], assisted=False, rows=case['rows'])])
        plan = ok.finish(master, scope, outcome)
        self.assertEqual(len(plan['filings']), 1)
        self.assertEqual(plan['filings'][0]['legalNameStatus'], 'legal former')
        outcome['candidate_details'] = [case['detail']]
        with patch.object(ok, 'confirms_competing_name', return_value=False), \
                patch.object(ok, 'matching_filing_office', return_value=False), \
                patch.object(ok.ok_verified_filing, 'filing_tax_id', return_value=(None, '')), \
                patch.object(ok.ok_verified_filing, 'recover') as forbidden:
            with self.assertRaises(ok.FilingIdentityReview) as caught:
                ok.finish(master, scope, outcome)
            forbidden.assert_not_called()
        self.assertEqual(caught.exception.candidates[0][1], case['detail']['name'])


if __name__ == '__main__':
    unittest.main()
