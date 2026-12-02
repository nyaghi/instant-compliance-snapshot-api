"""Exercise the ND lookup against local browser fixtures. No external requests."""
import json
import unittest
from types import SimpleNamespace

from playwright.sync_api import sync_playwright
from deployment.nd_search_progress import SearchProgress
from deployment.state_snapshots import CURRENT
from testing.nd_replay_helpers import cc


URL = 'https://firststop.sos.nd.gov/search/charitable'


class VerifiedForm(unittest.TestCase):
    def run_fixture(self, return_record, release_form):
        org = cc.checker.Organization('Your Hometown Heroes', '88-2672191')
        requests = []
        form = """
          <input placeholder="Search by name">
          <button aria-label="Execute search" onclick="searchRecords()">Search</button>
          <table><tr><td>0000123456</td><td><button onclick="showDetail()">Select</button></td></tr></table>
        """
        script = """
          function searchRecords() {
            fetch('/api/Records/charitablesearch', {method:'POST',
              headers:{'Content-Type':'application/json'},
              body:JSON.stringify({SEARCH_VALUE:document.querySelector('[placeholder]').value,
                STARTS_WITH_YN:false,ACTIVE_ONLY_YN:false})});
          }
          function showDetail() { fetch('/api/FilingDetail/charitable/1/false'); }
        """
        document = '<title>Fixture</title><input type="text" aria-label="Other field"><script>'+script
        if release_form:
            document += 'setTimeout(()=>{document.body.innerHTML='+json.dumps(form)+'}, 100);'
        document += '</script>'
        def route(r):
            if r.request.url == URL:
                return r.fulfill(status=403, content_type='text/html',
                                 headers={'cf-mitigated':'challenge'}, body=document)
            requests.append(r.request.url)
            if r.request.url.endswith('/api/Records/charitablesearch'):
                rows = {'1':{'TITLE':[org.organization_name],'ID':1,'RECORD_NUM':'0000123456',
                             'STATUS':'Active'}} if return_record else {}
                return r.fulfill(json={'template':['Name'], 'rows':rows})
            if r.request.url.endswith('/api/FilingDetail/charitable/1/false'):
                return r.fulfill(json={'DRAWER_DETAIL_LIST':[{'LABEL':'Status','VALUE':'Active'}]})
            r.abort()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(service_workers='block')
                page.route('**/*',route)
                progress = SearchProgress()
                token = CURRENT.set(SimpleNamespace(nd_progress=progress))
                try:
                    result = cc.search_nd_completed(page,org)
                finally:
                    CURRENT.reset(token)
                if not release_form:
                    self.assertEqual(page.locator('input').input_value(), '')
                return result, progress, requests
            finally:
                browser.close()

    def test_verified_search_with_detail(self):
        result, progress, requests = self.run_fixture(True, True)
        self.assertTrue(result.success)
        self.assertEqual(result.matched_registry_identifier, '0000123456')
        self.assertTrue(requests[-1].endswith('/api/FilingDetail/charitable/1/false'))

    def test_verified_search_with_zero_rows(self):
        result, progress, requests = self.run_fixture(False, True)
        self.assertTrue(result.success)
        self.assertEqual(result.status, cc.checker.STATUS_NOT_REGISTERED)
        self.assertTrue(progress.finished)
        self.assertEqual(len(requests), len(progress.finished))

    def test_other_textbox_cannot_resume_search(self):
        result, progress, requests = self.run_fixture(False, False)
        self.assertFalse(result.success)
        self.assertTrue(progress.verification_required)
        self.assertEqual(requests, [])
        self.assertEqual(progress.submitted, [])
