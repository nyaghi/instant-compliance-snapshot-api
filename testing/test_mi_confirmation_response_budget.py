"""Slow complete EIN confirmations must fit; stale or incomplete proof cannot pass."""
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import registry_snapshot_server as cc
from testing.run_mi_name_fallback_guardrails import frame_for, link

RESULTS = 'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx'


class ConfirmationBudget(unittest.TestCase):
    def run_case(self, name, ein, mode='empty', response_seconds=16, outer_seconds=60,
                 confirm=True):
        clock = [100.0]
        org = cc.checker.Organization(name, ein)
        digits = re.sub(r'\D', '', ein)
        formatted = digits[:2] + '-' + digits[2:]
        rows = [link(name, '58055', expiration='12/31/2037')] if mode == 'positive' else []
        frame = frame_for(rows)
        frame.url = RESULTS if mode != 'wrong_url' else 'https://example.org/'
        locator = frame.locator.return_value
        echo_ein = '99-9999999' if mode == 'wrong_echo' else formatted
        echo = ('Results for the following input: Organization Type: Charity or Public Safety Organization '
                f'EIN: {echo_ein}; {len(rows)} record(s) found')
        fields = {
            '#ctl00_MainContent_lblSearchResults': Mock(inner_text=Mock(return_value=echo)),
            '#ctl00_MainContent_GridView1': Mock(inner_text=Mock(return_value=(
                'Loading' if mode == 'partial' else 'No records found for your search criteria'))),
        }
        frame.locator.side_effect = lambda selector: fields.get(selector, locator)
        page = Mock()
        page._cc_mi_lookup_deadline = 100.0 + outer_seconds
        def open_form(_):
            clock[0] += 5.1  # Actual failures left about 14.9s after form readiness.
            return True
        @contextmanager
        def navigation(**kwargs):
            yield
            clock[0] += min(response_seconds, kwargs['timeout'] / 1000)
            if response_seconds * 1000 > kwargs['timeout']:
                raise TimeoutError('Source response not complete within remaining allowance')
        page.expect_navigation.side_effect = navigation
        module = SimpleNamespace(open_search_form=Mock(side_effect=open_form),
            find_results_frame=Mock(return_value=frame),
            body_text=Mock(return_value=f'{len(rows)} record(s) found'),
            format_ein=lambda _: formatted, normalize_name=cc.normalized_match_name,
            MI_SEARCH_URL='https://www.ag.state.mi.us/CharitableTrust/frmDefault.aspx')
        with patch.object(cc, 'state_extension_module', return_value=module), \
             patch.object(cc, 'patch_mi_module_for_fast_lookups'), \
             patch.object(cc.time, 'perf_counter', side_effect=lambda: clock[0]), \
             patch.object(cc, 'mi_name_fallback_queries', return_value=[name]):
            result = cc.search_mi_name_fallback(page, org, confirm_ein=confirm)
        return result, page, clock[0] - 100.0

    def test_slow_complete_confirmation_and_positive(self):
        for mode, status in [('empty', 'Not Registered'), ('positive', 'Current')]:
            result, _, elapsed = self.run_case('Public Charity Example', '12-3456789', mode)
            self.assertEqual(cc.public_status(result), status)
            self.assertTrue(result.success)
            self.assertGreater(elapsed, 20)

    def test_outer_deadline_and_optional_name_window_still_bound(self):
        for options in [dict(outer_seconds=18), dict(response_seconds=40), dict(confirm=False)]:
            result, _, elapsed = self.run_case('Public Charity Example', '12-3456789', **options)
            self.assertFalse(result.success)
            self.assertNotEqual(cc.public_status(result), 'Not Registered')
            self.assertLessEqual(elapsed, options.get('outer_seconds', 35))

    def test_slow_wrong_echo_partial_and_wrong_origin_stay_inconclusive(self):
        for mode in ['wrong_echo', 'partial', 'wrong_url']:
            result, _, _ = self.run_case('Public Charity Example', '12-3456789', mode)
            self.assertFalse(result.success)
            self.assertNotEqual(cc.public_status(result), 'Not Registered')

    @unittest.skipUnless(os.getenv('CC_MI_ROSTER500'), 'Recorded roster required')
    def test_500_distinct_organizations(self):
        roster = json.loads(Path(os.environ['CC_MI_ROSTER500']).read_bytes())
        self.assertEqual(len(roster), 500)
        self.assertEqual(len({re.sub(r'\D', '', x['ein']) for x in roster}), 500)
        modes = ['empty', 'positive', 'wrong_echo', 'partial', 'wrong_url', 'timeout']
        for index, org in enumerate(roster):
            mode = modes[index % len(modes)]
            with self.subTest(ein=org['ein'], mode=mode):
                result, _, _ = self.run_case(org.get('name') or org['organization_name'], org['ein'],
                    mode, response_seconds=40 if mode == 'timeout' else 16)
                self.assertEqual(result.success, mode in ['empty', 'positive'])
                if mode == 'positive':
                    self.assertEqual(cc.public_status(result), 'Current')
                elif mode == 'empty':
                    self.assertEqual(cc.public_status(result), 'Not Registered')
                else:
                    self.assertNotEqual(cc.public_status(result), 'Not Registered')
        if os.getenv('CC_MI_PROOF'):
            Path(os.environ['CC_MI_PROOF']).write_text(json.dumps(dict(passed=True,
                state='MI', distinct_organizations=500, controlled_response_cases=500, live_searches=0)))


if __name__ == '__main__':
    unittest.main()
