"""Independently captured complete searches, including nonmatching rows and empty grids."""
import json
from pathlib import Path
import tempfile
import time
import unittest

from playwright.sync_api import sync_playwright
import registry_snapshot_server as master
from deployment import ok_first_pass as ok, search_history, state_snapshots

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures/ok-pagination-20261227/complete-negatives'


class CompletedSourceNegatives(unittest.TestCase):
    def test_three_original_complete_plans_through_actual_parser_and_backend(self):
        cases = json.loads((FIXTURES / 'source-cases.json').read_bytes())
        self.assertEqual(len({c['organization']['ein'] for c in cases}), 3)
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(headless=True, args=['--host-resolver-rules=MAP * ~NOTFOUND'])
            self.addCleanup(lambda: browser.close() if browser.is_connected() else None)
            context = browser.new_context()
            context.route('**/*', lambda route: route.abort())
            store = state_snapshots.SQLiteStore(Path(tmp) / 'source.db')
            for case in cases:
                receipts = []
                for expected, source in zip(case['outcome']['receipts'], case['provenance']):
                    page = context.new_page()
                    page.route(ok.SEARCH_URL, lambda route, request, body=(FIXTURES / source['sanitized_visible_fixture']).read_bytes():
                               route.fulfill(content_type='text/html; charset=utf-8', body=body))
                    page.add_init_script("window.chrome={runtime:{id:'fixture',sendMessage:()=>Promise.resolve(null),onMessage:{addListener:fn=>window.fixtureRead=fn}}}")
                    page.goto(ok.SEARCH_URL)
                    page.add_script_tag(content=(ROOT / 'deployment/staging_connector/ok-search-page.js').read_text())
                    observed = page.evaluate("()=>new Promise(resolve=>fixtureRead({action:'ok-public-form',command:'inspect'},{id:'fixture'},resolve))")
                    self.assertEqual(observed['phase'], expected['phase'])
                    self.assertEqual(observed.get('rows', []), expected['rows'])
                    self.assertFalse(observed.get('paged'))
                    receipts.append(dict(expected, rows=observed.get('rows', [])))
                    page.close()
                result = ok.finish(master, dict(case['scope'], issued=time.time()),
                                   dict(phase='complete', receipts=receipts), store=store)
                self.assertEqual(result['status'], 'Not Registered')
                self.assertTrue(result['success'])
                history = search_history.loaded(result['search_history_url'].split('/')[2], store)[1]
                self.assertFalse(history.get('incomplete_search'))
                self.assertEqual([r['query']['name'] for r in history['queries']], case['scope']['terms'])
            browser.close()


if __name__ == '__main__':
    unittest.main()
