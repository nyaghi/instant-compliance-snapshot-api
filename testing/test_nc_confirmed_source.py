"""Signed decisions and real local browser rendering for NC evidence placement."""
import json, os, unittest
from pathlib import Path
from testing import test_nc_incomplete_review as legacy

ROOT = Path(__file__).resolve().parents[1]


class ConfirmedSource(legacy.IncompleteReview):
    # Keep the existing signed-request setup; the earlier suite runs separately.
    for _name in dir(legacy.IncompleteReview):
        if _name.startswith('test_'):
            locals()[_name] = None

    def test_500_signed_choices_and_actual_browser_comments(self):
        from playwright.sync_api import sync_playwright
        cases = json.loads(Path(os.environ['CC_NC_ROSTER500']).read_bytes())
        self.assertEqual(len(cases), 500)
        self.assertEqual(len({row['ein'] for row in cases}), 500)
        outcomes = []
        for case in cases:
            res, part = self.partial(case)
            original = self.handoff(res, part)
            accepted = self.decide(original, 'accept', 0)
            rejected = self.decide(accepted, 'reject', 0)
            undone = self.decide(accepted, 'clear', 0)
            switched = self.decide(accepted, 'accept', 2)
            self.assertEqual(accepted['status'], 'Pending')
            self.assertEqual(accepted['matched_registry_identifier'], 'NCAPP-90000001')
            self.assertEqual(switched['matched_registry_identifier'], 'NCAPP-90000003')
            self.assertFalse(accepted['nc_incomplete_source']['search_complete'])
            self.assertNotEqual(rejected['status'], 'Not Registered')
            self.assertFalse(undone['success'])
            outcomes.append(dict(ein=case['ein'], original=original, accepted=accepted,
                                 rejected=rejected, undone=undone, switched=switched))
        self.assertFalse(self.unexpected)
        proof = Path(os.environ['CC_NC_CONFIRMED_PROOF'])
        proof.with_suffix('.signed.json').write_text(json.dumps(outcomes), encoding='utf8')
        # Signed-server tests prohibit every socket, including Chromium's local
        # control pipe. End that harness before the isolated browser phase.
        self.doCleanups()
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            attempts = []
            page.route('**/*', lambda route: (attempts.append(route.request.url), route.abort()))
            page.set_content('<main id="comments"></main><section id="options"></section>')
            page.add_script_tag(content=(ROOT/'web-staging/identity-review.js').read_text(encoding='utf8'))
            results = page.evaluate('''rows => rows.map(row => {
              const main=document.querySelector('#comments'), options=document.querySelector('#options');
              const checks={};
              for (const kind of ['original','accepted','rejected','undone','switched']) {
                main.replaceChildren(); options.replaceChildren();
                CCIdentityReview.renderEvidence(main,row[kind]);
                CCIdentityReview.render(options,row[kind],async()=>{},async()=>{});
                checks[kind]={links:[...main.querySelectorAll('a')].map(a=>({text:a.textContent,href:a.getAttribute('href')})),
                  text:main.textContent, optionLinks:options.querySelectorAll('a').length};
              }
              return {ein:row.ein,checks};
            })''', outcomes)
            for row in results:
                for kind, suffix in [('accepted','90000001'),('switched','90000003')]:
                    check = row['checks'][kind]
                    self.assertEqual(check['links'], [dict(text='Open confirmed North Carolina record',
                        href='https://www.sosnc.gov/online_services/search/charities_profile/'+suffix)])
                    self.assertIn('Snapshot PDF unavailable', check['text'])
                    self.assertEqual(check['optionLinks'], 3)
                for kind in ['original','rejected','undone']:
                    self.assertFalse(row['checks'][kind]['links'])
            self.assertFalse(attempts)
            proof.write_text(json.dumps(dict(passed=True, distinct_organizations=500,
                signed_decision_paths=2500, actual_Chromium=True, live_searches=0,
                unexpected_network_attempts=0, rows=results), indent=2))
            browser.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
