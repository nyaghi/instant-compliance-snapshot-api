"""Actual Arkansas verification pages; no generated organizations or records."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
import registry_snapshot_server as master
from testing.test_post100_source_contracts import prior_function

ROOT = Path(__file__).parent / 'fixtures/post100-ar-verification-20261225'


class ArkansasVerification(unittest.TestCase):
    def test_actual_challenge_stops_submitted_query_before_parsing_or_fanout(self):
        # UI/navigation boundaries are doubles. The organization, submitted
        # query and challenge body are the unchanged independent captures.
        # This adapter control is not another organization or full-path gate.
        for case in json.loads((ROOT / 'receipts.json').read_bytes()):
            with self.subTest(ein=case['ein']):
                raw = (ROOT / case['html']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['sha256'])
                body = case['body'] + '\n' + raw.decode('utf8')
                page = MagicMock()
                page.url = case['source_url']
                org = master.checker.Organization(case['name'], case['ein'])
                with patch.object(master, 'known_names_for_ein', return_value=[]), \
                     patch.object(master, 'ar_reviewed_search_plan', return_value=([case['query']], {})), \
                     patch.object(master, 'ar_wait_for_search_form', return_value=True), \
                     patch.object(master, 'registry_page_body', side_effect=['Enter a name', body]), \
                     patch.object(master, 'initial_source_call', side_effect=lambda state, fn, *a, **kw: fn(*a, **kw)), \
                     patch.object(master, 'safe_wait_for_network_idle'), \
                     patch.object(master, 'ar_wait_for_bound_result'), \
                     patch.object(master, 'ar_result_rows') as parse:
                    result = master.search_ar_precise(page, org)
                self.assertEqual(result.status, 'Site Not Reachable')
                self.assertEqual(result.status_reason, 'AR_SOURCE_ACCESS_BLOCKED')
                self.assertFalse(result.success)
                self.assertEqual(result.queries_attempted, [case['query']])
                self.assertEqual(result.queries_completed, [])
                self.assertEqual(page.goto.call_count, 1)
                self.assertEqual(page.get_by_role.return_value.click.call_count, 1)
                parse.assert_not_called()

    def test_three_actual_submitted_queries_are_source_blocks(self):
        cases = json.loads((ROOT / 'receipts.json').read_bytes())
        self.assertEqual(len({r['ein'] for r in cases}), 3)
        old = prior_function('registry_snapshot_server.py', 'ar_blocked_source_page', vars(master))
        for case in cases:
            with self.subTest(ein=case['ein']):
                raw = (ROOT / case['html']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['sha256'])
                png = (ROOT / case['png']).read_bytes()
                self.assertEqual(hashlib.sha256(png).hexdigest(), case['png_sha256'])
                body = case['body'] + '\n' + raw.decode('utf8')
                self.assertFalse(old(body))
                self.assertTrue(master.ar_blocked_source_page(body))
                # Supplemental guards retain usable results and ignore script-only words.
                self.assertFalse(master.ar_blocked_source_page('No Results Found\n' + body))
                self.assertFalse(master.ar_blocked_source_page('Registration Date\n' + body))
                self.assertFalse(master.ar_blocked_source_page('<html><script>captcha</script></html>'))


if __name__ == '__main__':
    unittest.main()
