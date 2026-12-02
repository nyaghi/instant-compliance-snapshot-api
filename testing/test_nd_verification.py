import unittest
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from deployment.nd_search_progress import SearchProgress, verification_page
from deployment.state_snapshots import CURRENT
from testing.nd_replay_helpers import cc

URL = 'https://firststop.sos.nd.gov/search/charitable'

def challenged_lookup(name, ein, previous=None):
    progress = SearchProgress()
    progress.submitted.extend(previous or [])
    page = MagicMock()
    page.goto.return_value = NS(url=URL, headers={'cf-mitigated':'challenge'}, status=403)
    from playwright.sync_api import TimeoutError as FormTimeout
    page.locator.return_value.first.wait_for.side_effect = FormTimeout("form unavailable")
    org = cc.checker.Organization(name, ein)
    def lookup(*args):
        result = cc.search_nd_completed(page, org)
        assert not result.success and result.status_reason == 'ND_BROWSER_VERIFICATION_REQUIRED'
        return dict(state='ND', status=result.status, success=False, source_url=result.source_url,
                    source_note=result.source_note, organization_name=name, ein=ein)
    token = CURRENT.set(NS(nd_progress=progress))
    try:
        with patch.object(cc, 'run_state_lookup', side_effect=lookup) as runner:
            result = cc._run_single_state_lookup_reliably_core(name, ein, 'ND')
            runner.assert_called_once()
        page.goto.assert_called_once()
        page.locator.return_value.first.wait_for.assert_called_once()
        page.expect_response.assert_not_called()
        return result
    finally:
        CURRENT.reset(token)

class Verification(unittest.TestCase):
    def test_observed_page_only(self):
        self.assertTrue(verification_page(NS(url=URL,headers={'cf-mitigated':'challenge'}),URL))
        for res in (None, NS(url=URL,headers={}), NS(url=URL,headers={'server':'cloudflare'}),
                    NS(url=URL+'/other',headers={'cf-mitigated':'challenge'})):
            self.assertFalse(verification_page(res,URL))
    def test_registry_grants_access_in_same_tab(self):
        from testing.nd_replay_helpers import run
        org = cc.checker.Organization("Marist University", "14-1442493")
        navigation = NS(url=URL, headers={'cf-mitigated':'challenge'})
        progress = SearchProgress()
        result, terms = run(org, [], lambda query: {}, progress, navigation=navigation)
        self.assertTrue(result.success)
        self.assertEqual(result.status, cc.checker.STATUS_NOT_REGISTERED)
        self.assertTrue(terms)
        self.assertFalse(progress.verification_required)

    def test_first_or_subsequent_navigation(self):
        for previous, phrase in (([], 'could not submit'), (['Earlier alias'], 'could not finish')):
            with self.subTest(previous=previous):
                result=challenged_lookup('Marist University','14-1442493',previous)
                self.assertIn(phrase, result['comments'])
                self.assertEqual(result['status'],'Unable to Confirm')
                self.assertEqual(result['semantic_attempts'],1)
