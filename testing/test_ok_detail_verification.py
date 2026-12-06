"""Exercise the first detail read and the same-document continuation in a browser."""
import html
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock

from playwright.sync_api import sync_playwright

from deployment.ok_source import DETAIL_URL, DetailVerificationPending, read_detail


GATE = "Security Verification\nPlease complete the verification below to view entity detail."


class OklahomaDetail(unittest.TestCase):
    def test_verified_detail_in_same_tab(self):
        roster_file = os.getenv("CC_OK_TEST_ROSTER")
        organizations = (json.loads(Path(roster_file).read_text(encoding="utf-8-sig"))
                         if roster_file else [{"name": "Northeast Hospital Corporation", "ein": "04-2121317"}])
        self.assertEqual(len({row["ein"] for row in organizations}), len(organizations))
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page()
                page.route("**/*", lambda route: route.fulfill(content_type="text/html",
                                                              body="<main>" + GATE.replace("\n", "<br>") + "</main>"))
                for index, organization in enumerate(organizations):
                    identifier = str(4313036918 + index)
                    page.goto(DETAIL_URL + identifier)
                    before = page.locator("body").inner_text()
                    self.assertEqual(before, GATE)
                    markup = ("<div id='charityDetailCard'>Entity Name:<br>" + html.escape(organization["name"])
                              + "<br>Filing Number:<br>" + identifier + "<br>Status:<br>Expired</div>")
                    page.evaluate("(markup) => {setTimeout(() => {document.body.innerHTML = markup}, 10)}", markup)
                    after = read_detail(page, identifier, before, lambda: page.locator("body").inner_text(), lambda: 1500)
                    self.assertIn(organization["name"], after)
                    self.assertIn(identifier, after)
                    # Healthy records never schedule a wait or a second read.
                    self.assertEqual(read_detail(page, identifier, after, self.fail, self.fail), after)
                page.goto(DETAIL_URL + identifier)
                with self.assertRaises(DetailVerificationPending):
                    read_detail(page, identifier, GATE, self.fail, lambda: 50)
                page.set_content("<div id='charityDetailCard'>Filing Number:<br>99999</div>")
                with self.assertRaisesRegex(ValueError, "selected filing number"):
                    read_detail(page, identifier, GATE, lambda: page.locator("body").inner_text(), lambda: 500)
                with self.assertRaisesRegex(ValueError, "detail URL"):
                    read_detail(page, "99999", GATE, self.fail, self.fail)
            finally:
                browser.close()

    def test_existing_deadline_is_honored(self):
        page = Mock()
        page.url = DETAIL_URL + "4313036918"
        with self.assertRaises(DetailVerificationPending):
            read_detail(page, "4313036918", GATE, self.fail, Mock(side_effect=TimeoutError))
        page.locator.return_value.wait_for.assert_not_called()
