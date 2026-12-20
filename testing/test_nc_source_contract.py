"""Real source-shape regressions plus explicitly supplemental contract controls."""
import ast
import copy
import json
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

import registry_snapshot_server as server
from testing.test_nc_numberless_exempt import fields, ACTUAL, PENDING

ROOT = Path(__file__).resolve().parents[1]
PROTEUS = json.loads((ROOT/'testing/fixtures/nc-proteus-numberless-denied-20261219.json').read_text(encoding='utf-8'))
DENIED = fields(PROTEUS['cards'][0])
URL = 'https://www.sosnc.gov/online_services/search/Charities_Results'
SOURCE = ROOT/'deployment/staging_connector/registry-content.js'


class MasterSourceContract(unittest.TestCase):
    def test_actual_denied_row_is_readable_without_approving_or_excluding_it(self):
        original = subprocess.check_output(['git','show','65e415f40afb4eae18d9647dfea1d4fd4b38cdde:registry_snapshot_server.py'],cwd=ROOT,text=True,encoding='utf-8')
        fn = next(n for n in ast.parse(original).body if getattr(n,'name','')=='nc_charity_record_evidence')
        scope = dict(vars(server))
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'deployed-NC-parser','exec'),scope)
        with self.assertRaises(ValueError):scope['nc_charity_record_evidence'](DENIED)
        row = server.nc_charity_record_evidence(DENIED)
        self.assertEqual(row['name'], DENIED['CSL Legal Name'])
        self.assertEqual(row['raw_status'], 'Denied')
        self.assertEqual(row['status'], 'Unable to Confirm')
        self.assertTrue(row['unsupported_registration_scope'])
        self.assertNotIn('unissued_application', row)
        self.assertNotIn('non_charity_scope', row)
        self.assertEqual(row['url'], DENIED['profile_url'])

    def test_known_source_rows_keep_their_existing_interpretation(self):
        rows=[fields(c) for c in ACTUAL['cards']]
        rows += [json.loads((ROOT/'testing/fixtures/nc-denied-exempt.json').read_text())]
        original = subprocess.check_output(['git','show','65e415f40afb4eae18d9647dfea1d4fd4b38cdde:registry_snapshot_server.py'],cwd=ROOT,text=True,encoding='utf-8')
        fn = next(n for n in ast.parse(original).body if getattr(n,'name','')=='nc_charity_record_evidence')
        scope=dict(vars(server));exec(compile(ast.Module(body=[fn],type_ignores=[]),'baseline-master','exec'),scope)
        with patch.object(server,'trial_identity',return_value={'permanent_staging':True}):
            scope['trial_identity']=server.trial_identity
            for observed in rows:
                self.assertEqual(server.nc_charity_record_evidence(observed,search_card=True),
                                 scope['nc_charity_record_evidence'](observed,search_card=True))

    def test_supplemental_unknown_scope_matrix_cannot_manufacture_registration_or_dates(self):
        # These mutations are adverse controls, not independent organization cases.
        for kind in ['Charitable Organization','CSL Exempt Organization','In-Process','Not Determined','Unrecognized Category']:
            for raw in ['Unknown Source Status','Active','Denied','In-Process']:
                for identifier in ['', 'SL991234']:
                    observed=dict(DENIED, **{'CSL Type':kind,'Status':raw,'License':identifier})
                    row=server.nc_charity_record_evidence(observed)
                    if row.get('unsupported_registration_scope'):
                        self.assertEqual(row['status'],'Unable to Confirm')
                        self.assertFalse(row.get('non_charity_scope'))
                        self.assertFalse(row.get('unissued_application'))
                        self.assertFalse(row.get('expiration'))
                    self.assertNotEqual(row['status'],'Not Registered')
        for change in [{'CSL Type':''},{'Status':''},{'License':'INVALID123'},
                       {'profile_url':'https://wrong.example/123'},{'CSL Legal Name':''},
                       {'display_name':'Different identity'}, {'Expiration Date':'not-a-date'}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                server.nc_charity_record_evidence(DENIED|change)

    def test_plausible_unknown_record_still_prevents_a_definitive_negative(self):
        org=server.checker.Organization(DENIED['CSL Legal Name'],'043243004')
        def source(query):
            self.assertEqual(query['operation'],'search')
            return dict(query=query,state='NC',complete=True,verification_pending=False,
                        search_mode=query.get('search_mode','STARTS_WITH'),rows=[copy.deepcopy(DENIED)],total=1)
        token=server.REVIEWED_NAME_CONTEXT.set({org.ein:(org.organization_name,)})
        try:
            with patch.object(server,'trial_identity',return_value={'permanent_staging':True}), \
                 patch.object(server,'licensed_charity_names',return_value=([org.organization_name],[])), \
                 patch.object(server,'identity_fetch',side_effect=AssertionError('No network in local test')):
                result=server.final_four_browser_lookup(org,'NC',source,time.monotonic()+10)
                self.assertFalse(result.success)
                self.assertNotEqual(result.status,'Not Registered')
                review=result._cc_identity_review
                self.assertTrue(review['search_complete'])
                self.assertEqual(review['records'][0]['url'],DENIED['profile_url'])
                self.assertEqual(review['records'][0]['_identity_outcome'],'possible')
        finally:server.REVIEWED_NAME_CONTEXT.reset(token)


class NativeSourceContract(unittest.TestCase):
    def test_original_complete_proteus_page_fails_deployed_reader_and_passes_structural_reader(self):
        from playwright.sync_api import sync_playwright
        markup='<meta charset="utf-8"><main><p>Records Found: 2</p><p>Words: Starting With Organization Name PROTEUS Search Time 12/19/2026</p><section id="resultsSection">'
        markup+=''.join(c['button_html']+c['panel_html'] for c in PROTEUS['cards'])+'</section></main>'
        baseline=subprocess.check_output(['git','show','65e415f40afb4eae18d9647dfea1d4fd4b38cdde:deployment/staging_connector/registry-content.js'],cwd=ROOT,text=True,encoding='utf-8')
        attempts=[]
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(headless=True)
            for repaired,code in [(False,baseline),(True,SOURCE.read_text(encoding='utf-8'))]:
                context=browser.new_context()
                def route(request):
                    if request.request.url==URL:request.fulfill(status=200,content_type='text/html',body=markup)
                    else:attempts.append(request.request.url);request.abort()
                context.route('**/*',route);page=context.new_page();page.goto(URL)
                page.add_script_tag(content='''window.chrome={runtime:{id:'local-fixture',onMessage:{addListener(){}}}};
                  document.addEventListener('click',e=>{const b=e.target.closest('button[aria-controls]');if(b){
                    b.setAttribute('aria-expanded','true');document.getElementById(b.getAttribute('aria-controls')).hidden=false;}});''')
                marker='  async function handle(m) {'
                self.assertEqual(code.count(marker),1)
                page.add_script_tag(content=code.replace(marker,'  globalThis.NCContract={ncRows};\n'+marker))
                result=page.evaluate('''async()=>{try{return await NCContract.ncRows({state:'NC',operation:'search',name:'PROTEUS'});}
                  catch(e){return{error:e.message,field:e.ncCardField};}}''')
                if not repaired:self.assertEqual(result,{'error':'REGISTRY_NC_CARD_CHANGED','field':'license-header'})
                else:
                    self.assertTrue(result['ok']);self.assertEqual(result['evidence']['total'],2)
                    for observed,card in zip(result['evidence']['rows'],PROTEUS['cards']):
                        for key,value in fields(card).items():self.assertEqual(observed[key],value)
                context.close()
            browser.close()
        self.assertFalse(attempts)


if __name__=='__main__':unittest.main()
