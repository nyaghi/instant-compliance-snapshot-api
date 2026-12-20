"""Observed NC cards in isolated Chromium; controlled inputs are not live searches."""
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'testing/fixtures/nc-families-pending-exempt-20261219.json'
ACTUAL = json.loads(FIXTURE.read_text(encoding='utf-8'))
SOURCE = ROOT / 'deployment/staging_connector/registry-content.js'
URL = 'https://www.sosnc.gov/online_services/search/Charities_Results'


def fields(card):
    result = {x['label'].rstrip(':'): re.sub(r'\s+', ' ', x['value']).strip()
              for x in card['fields']}
    legal = [re.sub(r'\s+', ' ', x['value']).strip() for x in card['fields']
             if x['label'] == 'CSL Legal Name:']
    other = [re.sub(r'\s+', ' ', x['value']).strip() for x in card['fields']
             if x['label'] == 'CSL DBA Name:']
    display = re.sub(r'\s+', ' ', card['header'].split('•')[0]).strip()
    result.pop('CSL DBA Name', None)
    result['CSL Legal Name'] = legal[0]
    result['display_name'] = display
    result['aliases'] = list(dict.fromkeys(n for n in legal + other if n != display))
    result.setdefault('License', '')
    result.setdefault('Expiration Date', '')
    result['profile_url'] = card['profile_links'][0]['url']
    return result


PENDING = next(fields(c) for c in ACTUAL['cards']
               if fields(c)['CSL Type'] == 'CSL Exempt Organization'
               and fields(c)['Status'] == 'In-Process')


class MasterPendingExemption(unittest.TestCase):
    def test_all_twenty_seven_actual_cards_remain_readable_and_pending_is_not_exempt(self):
        import registry_snapshot_server as server
        with patch.object(server, 'trial_identity', return_value={'origin': 'local'}):
            parsed = [server.nc_charity_record_evidence(fields(c), search_card=True)
                      for c in ACTUAL['cards']]
        self.assertEqual(len(parsed), 27)
        pending = next(r for r in parsed if r['name'] == PENDING['CSL Legal Name'])
        self.assertEqual(pending['status'], 'Pending')
        self.assertTrue(pending['unissued_application'])
        self.assertIsNone(pending['expiration'])
        self.assertEqual(pending['identifier'], 'NCAPP-' + PENDING['profile_url'].rsplit('/', 1)[1])
        target = next(r for r in parsed if r['identifier'] == 'SL007298')
        self.assertEqual(str(target['extension_end']), '2027-01-15')

    def test_500_distinct_controlled_inputs_preserve_pending_dates_identity_and_adverse_guards(self):
        import registry_snapshot_server as server
        roster = json.loads(Path(os.environ['CC_NC_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({r['ein'] for r in roster}), 500)
        for i, org in enumerate(roster):
            row = dict(PENDING, **{'CSL Legal Name': org['name'], 'display_name': org['name'],
                                  'profile_url': URL.replace('Charities_Results', 'charities_profile/') + str(91000000+i)})
            result = server.nc_charity_record_evidence(row)
            self.assertEqual(result['status'], 'Pending')
            self.assertTrue(result['unissued_application'])
            for change in [{'Expiration Date': '1/1/2027'}, {'Extension End Date': '1/1/2027'},
                           {'Status': ''}, {'CSL Type': ''}, {'License':'INVALID123'},
                           {'profile_url': 'https://wrong.example/123'}]:
                with self.subTest(ein=org['ein'], change=change), self.assertRaises(ValueError):
                    server.nc_charity_record_evidence(row | change)
            for change in [{'Status':'Current Active'}, {'CSL Type':'Unknown'}]:
                observed=server.nc_charity_record_evidence(row | change)
                self.assertTrue(observed['unsupported_registration_scope'])
                self.assertEqual(observed['status'],'Unable to Confirm')

    def test_observed_pending_exemption_does_not_change_thirty_modeled_signed_positive_workflows(self):
        from testing import test_oct19_integration as integration
        original = Path.read_text
        output_path = ROOT / 'testing/fixtures/oct19-nc-collector-outputs.json'
        outputs = json.loads(original(output_path))
        for i, output in enumerate(outputs):
            evidence = output['evidence']
            evidence['rows'].insert(0 if i % 2 else len(evidence['rows']), copy.deepcopy(PENDING))
            evidence['total'] = len(evidence['rows'])
        def read(path, *args, **kwargs):
            return json.dumps(outputs) if path == output_path else original(path, *args, **kwargs)
        case = integration.Integration('test_modeled_collector_outputs_complete_thirty_signed_positive_workflows')
        with patch.object(Path, 'read_text', read):
            try:
                case.test_modeled_collector_outputs_complete_thirty_signed_positive_workflows()
            finally:
                case.doCleanups()


class NativeObservedCards(unittest.TestCase):
    def test_actual_layout_baseline_failure_repaired_collection_and_500_distinct_query_inputs(self):
        from playwright.sync_api import sync_playwright
        roster = json.loads(Path(os.environ['CC_NC_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({r['ein'] for r in roster}), 500)
        markup = '<meta charset="utf-8"><main><p>Records Found: 27</p><p id="querySummary">Words: Starting With Organization Name Families of Search Time 12/19/2026</p><section id="resultsSection">'
        markup += ''.join(c['button_html'] + c['panel_html'] for c in ACTUAL['cards']) + '</section></main>'
        bootstrap = '''window.chrome={runtime:{id:'offline-fixture',onMessage:{addListener(){}}}};
        document.addEventListener('click',event=>{const b=event.target.closest('button[aria-controls]');
          if(b){b.setAttribute('aria-expanded','true');document.getElementById(b.getAttribute('aria-controls')).hidden=false;}});'''
        marker = '  async function handle(m) {'
        def expose(code):
            self.assertEqual(code.count(marker), 1)
            return code.replace(marker, '  globalThis.testNCCard={ncRows};\n' + marker)
        baseline = subprocess.check_output(['git', 'show', 'ead03e7547c69cd9681af4b5b255bdf9d0b6eed3:deployment/staging_connector/registry-content.js'], cwd=ROOT, text=True, encoding='utf-8')
        attempts = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            for repaired, code in [(False, baseline), (True, SOURCE.read_text(encoding='utf-8'))]:
                context = browser.new_context()
                def route(request):
                    if request.request.url == URL:
                        request.fulfill(status=200, content_type='text/html', body=markup)
                    else:
                        attempts.append(request.request.url)
                        request.abort()
                context.route('**/*', route)
                page = context.new_page()
                page.goto(URL)
                page.add_script_tag(content=bootstrap)
                page.add_script_tag(content=expose(code))
                result = page.evaluate('''async()=>{try{return await testNCCard.ncRows({state:'NC',operation:'search',name:'Families of'});}
                    catch(e){return {error:e.message,field:e.ncCardField};}}''')
                if not repaired:
                    self.assertEqual(result, {'error': 'REGISTRY_NC_CARD_CHANGED', 'field': 'license-header'})
                else:
                    self.assertTrue(result.get('ok'), result)
                    self.assertEqual(result['evidence']['total'], 27)
                    for observed, actual in zip(result['evidence']['rows'], ACTUAL['cards']):
                        expected = fields(actual)
                        for key, value in expected.items():
                            self.assertEqual(observed[key], value)
                    proof = page.evaluate('''async roster=>{const proof=[];for(const org of roster){
                      document.querySelector('#querySummary').textContent='Words: Starting With Organization Name '+org.name+' Search Time 12/19/2026';
                      const r=await testNCCard.ncRows({state:'NC',operation:'search',name:org.name});
                      proof.push({ein:org.ein,query:r.evidence.query.name,rows:r.evidence.rows.length,
                        pending:r.evidence.rows.filter(x=>!x.License).length});}return proof;}''', roster)
                    self.assertEqual(len(proof), 500)
                    self.assertTrue(all(x['rows'] == 27 and x['pending'] == 2 for x in proof))
                    if os.getenv('CC_NC_NUMBERLESS_PROOF'):
                        Path(os.environ['CC_NC_NUMBERLESS_PROOF']).write_text(json.dumps(dict(
                            passed=True, distinct_organization_inputs=500, actual_source_card_sets=1,
                            actual_source_cards=27, independently_captured_source_queries=1,
                            qualifies_for_500_organization_gate=False, synthetic_query_inputs=500,
                            live_searches=0, original_baseline_failed=True,
                            controlled_query_inputs=True, source_names_and_statuses_unchanged=True,
                            rows=proof), indent=2), encoding='utf-8')
                context.close()
            browser.close()
        self.assertFalse(attempts)


if __name__ == '__main__':
    unittest.main()
