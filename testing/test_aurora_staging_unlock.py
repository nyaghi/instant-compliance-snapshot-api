import os
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright
from deployment import performance_lab as lab, staging_browser_sign_in as access

EMAIL = 'tester@compliance-express.com'
KEY = 'fixture-key-for-local-test'
ORIGIN = 'https://aurora.example'


class AuroraUnlockTests(unittest.TestCase):
    def test_unlock_uses_the_workflow_account_and_key(self):
        for origin, token, account, expected in [
            (ORIGIN, KEY, True, 200), (ORIGIN, 'wrong', True, 403),
            (ORIGIN, KEY, False, 403), ('https://other.example', KEY, True, 403),
        ]:
            with self.subTest(origin=origin, account=account, expected=expected):
                headers = Message()
                for k, v in {'Origin': origin, 'Sec-Fetch-Site': 'same-origin',
                             'Authorization': 'Bearer ' + token, 'X-CC-Staging-Email': EMAIL}.items():
                    headers[k] = v
                handler = SimpleNamespace(headers=headers, _send_json=Mock())
                access.verify_unlock(handler, KEY, ORIGIN, lambda e, p: account and e == EMAIL and p == KEY)
                status, _, response_headers = handler._send_json.call_args.args
                self.assertEqual(status, expected)
                self.assertNotIn('WWW-Authenticate', response_headers)
                self.assertEqual(access.valid_session(response_headers.get('Set-Cookie', ''), KEY), expected == 200)

    def test_edge_unlock_and_repeated_denials(self):
        identity = {'origin': ORIGIN, 'permanent_staging': True}
        with patch.dict(os.environ, CE_PERMANENT_STAGING='1'), patch.object(lab, 'trial_identity', return_value=identity):
            html = lab.final_four_asset('index.html', (lab.ROOT/'web-staging/index.html').read_text(encoding='utf-8'))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page()
            def reply(route):
                request = route.request
                if request.url == ORIGIN + '/':
                    return route.fulfill(content_type='text/html', body=html)
                if request.url == ORIGIN + access.VERIFY_PATH:
                    ok = request.headers.get('authorization') == 'Bearer ' + KEY
                    return route.fulfill(status=200 if ok else 403, json={'verified': ok})
                if request.url == ORIGIN + '/api/workflow':
                    return route.fulfill(status=403, headers={'X-CC-Staging-Access': 'required'}, json={})
                return route.fulfill(status=204)
            page.route('**/*', reply)
            try:
                page.goto(ORIGIN + '/')
                # Vendor CSS requests stay offline in this fixture.
                page.add_style_tag(content='.hidden { display: none !important; }')
                page.locator('#stagingEmail').fill(EMAIL)
                page.locator('#stagingPasscode').fill('incorrect')
                page.locator('#stagingUnlockButton').click()
                page.get_by_text('was rejected', exact=False).first.wait_for()
                self.assertFalse(page.locator('#appShell').is_visible())
                page.locator('#stagingPasscode').fill(KEY)
                page.locator('#stagingUnlockButton').click()
                page.locator('#appShell').wait_for()
                page.evaluate("""async () => {
                  window.signInEvents = 0;
                  window.addEventListener('cc-staging-sign-in-required', () => ++window.signInEvents);
                  await Promise.all([1, 2, 3].map(() => fetch('/api/workflow', {method:'POST'})));
                }""")
                self.assertEqual(page.evaluate('window.signInEvents'), 1)
                self.assertTrue(page.locator('#stagingGate').is_visible())
                self.assertFalse(page.locator('#appShell').is_visible())
            finally:
                browser.close()
