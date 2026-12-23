"""RLC plus two native controlled cache losses; adverse mutations are synthetic."""
import copy
import json
import socket
import subprocess
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import dc_boss_discovery as dc
from testing.test_dc_boss_discovery import scope, searches

FIXTURE = json.loads((Path(__file__).parent/'fixtures/dc-rlc-cache-recovery-20261222.json').read_bytes())


def recovered_outcome():
    s = scope(FIXTURE['organization'], FIXTURE['ein'], FIXTURE['contains_queries'])
    now = time.time()
    rows = []
    keys = {'licenseId','licenseNumber','licenseeName','licenseActivity','licenseMultipleActivties',
            'effectiveDate','licenseEndDate','licenseeAddress'}
    address = {'streetAddress1','streetAddress2','city','state','zip5','country','fullAddress'}
    for response in FIXTURE['license_responses']:
        raw = response['data']['licensingResults'][0]
        row = {k: copy.deepcopy(raw[k]) for k in keys}
        row['licenseeAddress'] = {k: row['licenseeAddress'].get(k) for k in address}
        rows.append(row)
    outcome = searches(s, [])
    receipt = outcome['receipts'][1]
    receipt.update(rows=rows, count=3, submitted_at=now-.8, completed_at=now)
    receipt['cache_recovery'] = dict(kind='rendered-grid-exact-licenses-v1',
        before={'Business Results':0,'Licensing Results':0},
        after={'Business Results':444728,'Licensing Results':3},enumerated_at=now-.7,
        enumerated=copy.deepcopy(FIXTURE['rendered']),licenses=[
            dict(**ref,http_status=200,comparison='Exact Match',search_type='License Number',count=1,
                 submitted_at=now-.6+i*.1,completed_at=now-.55+i*.1)
            for i,ref in enumerate(FIXTURE['rendered'])])
    return s, outcome


class CacheRecovery(unittest.TestCase):
    def setUp(self):
        blocker = patch.object(socket.socket,'connect',side_effect=AssertionError('No live network in replay'))
        blocker.start();self.addCleanup(blocker.stop)

    def test_two_native_controlled_cache_losses_retain_real_positive_records_and_all_searches(self):
        cases=json.loads((Path(__file__).parent/'fixtures/dc-native-controlled-cache-20261223.json').read_bytes())['cases']
        prior=types.ModuleType('deployed_dc_discovery')
        code=subprocess.check_output(['git','show','192e52d2a2bf841f420669fac3c6b32369c0fe4e:deployment/dc_boss_discovery.py'])
        exec(compile(code,'deployed_dc_discovery.py','exec'),prior.__dict__)
        keys={'licenseId','licenseNumber','licenseeName','licenseActivity','licenseMultipleActivties','effectiveDate','licenseEndDate','licenseeAddress'}
        addresses={'streetAddress1','streetAddress2','city','state','zip5','country','fullAddress'}
        def rows(body):
            out=[]
            for source in body['data']['licensingResults']:
                row={key:copy.deepcopy(source[key]) for key in keys}
                row['licenseeAddress']={key:source['licenseeAddress'].get(key) for key in addresses}
                out.append(row)
            return out
        for case in cases:
            org=case['organization'];s=scope(org['name'],org['ein'],[q['term'] for q in case['searches']])
            s['alternate_names']=org['aliases'];outcome=searches(s,[]);now=time.time()
            for receipt,source in zip(outcome['receipts'],case['searches']):
                values=rows(source['response'])
                if source['term']==case['query']:
                    values=[row for packet in case['licenses'] for row in rows(packet['response'])]
                    receipt.update(submitted_at=now-.8,completed_at=now)
                    receipt['cache_recovery']=dict(kind='rendered-grid-exact-licenses-v1',before=case['before'],after=case['after'],enumerated_at=now-.7,
                        enumerated=case['enumerated'],licenses=[dict(**ref,http_status=200,comparison='Exact Match',search_type='License Number',count=1,
                            submitted_at=now-.6+i*.1,completed_at=now-.55+i*.1) for i,ref in enumerate(case['enumerated'])])
                receipt.update(rows=values,count=len(values))
            with self.subTest(ein=org['ein']),patch.dict(master.PUBLIC_PROFILE_CACHE,{org['ein']:{'organization':case['ein_profile']}}),patch.object(master,'NY_CONNECTOR_SIGNING_KEY','isolated-source-cache-replay-key-not-a-deployed-key'*2):
                old_receipts,_=prior.searches(s,outcome)
                self.assertNotIn('cache_recovery',next(r for r in old_receipts if r['term']==case['query']))
                receipts,targets=dc.searches(s,outcome)
                self.assertEqual([r['term'] for r in receipts],s['terms'])
                recovered=next(r for r in receipts if r['term']==case['query'])
                self.assertEqual(recovered['cache_recovery']['enumerated'],case['enumerated'])
                self.assertEqual(len(recovered['rows']),case['after']['Licensing Results'])
                self.assertTrue(targets)
                prepared=dc.prepare_details(master,s,outcome)
                self.assertEqual(prepared['phase'],'inspect')
                signed=master.identity_review_unpack(prepared['token'],*s['owner'])
                self.assertEqual(len(dc.retained_receipts(signed)),len(case['searches']))

    def test_actual_native_grid_and_all_full_number_responses_keep_the_complete_scope(self):
        s, outcome = recovered_outcome()
        receipts, targets = dc.searches(s, outcome)
        self.assertEqual(targets, [])
        self.assertEqual([r['term'] for r in receipts], FIXTURE['contains_queries'])
        self.assertEqual(len(receipts[1]['rows']), 3)
        self.assertEqual(receipts[1]['cache_recovery']['enumerated'], FIXTURE['rendered'])
        result = dc.prepare_details(master,s,outcome)['result']
        self.assertEqual(result['status'], 'Not Registered')
        self.assertTrue(all(r['licenseMultipleActivties'] is None for r in outcome['receipts'][1]['rows']))

    def test_stale_partial_changed_or_unbound_recovery_cannot_establish_absence(self):
        mutations = [
            lambda p: p.update(before=copy.deepcopy(p['after'])),
            lambda p: p['after'].update({'Licensing Results':2}),
            lambda p: p.update(enumerated=p['enumerated'][:-1]),
            lambda p: p.update(licenses=p['licenses'][:-1]),
            lambda p: p['licenses'][0].update(identifier='99999999'),
            lambda p: p['licenses'][0].update(comparison='Contains'),
            lambda p: p['licenses'][0].update(http_status=500),
            lambda p: p['licenses'][0].update(count=True),
            lambda p: p['licenses'][0].update(submitted_at=time.time()+100),
            lambda p: p.update(enumerated_at=float('nan')),
        ]
        for mutate in mutations:
            s, outcome = recovered_outcome()
            mutate(outcome['receipts'][1]['cache_recovery'])
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                dc.prepare_details(master,s,outcome)

    def test_full_secondary_activity_is_preserved_for_master_inspection(self):
        s, outcome = recovered_outcome()
        outcome['receipts'][1]['rows'][2]['licenseMultipleActivties'] = ['Charitable Solicitation']
        _, targets = dc.searches(s,outcome)
        self.assertEqual([r['licenseNumber'] for r in targets], ['400323808946'])

    def test_existing_care_contains_scope_is_not_replaced_by_empty_exact(self):
        required, generated = master.licensed_charity_names(master.checker.Organization('CARE','131685039'))
        terms, _ = master.dc_boss_contains_plan(required+generated,reviewed_names=required)
        self.assertIn('CARE',terms)
        s = scope('CARE','131685039',terms)
        self.assertNotIn('exact_terms',dc.request(s,'discover',terms=terms))


class NativeGrid(unittest.TestCase):
    def test_the_unchanged_public_dom_enumerates_all_three_records(self):
        from playwright.sync_api import sync_playwright
        root = Path(__file__).resolve().parents[1]
        step = subprocess.check_output(['node','-e',
            "process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').pageStep.toString())"],
            cwd=root,text=True,encoding='utf8')
        html = (root/'testing/fixtures/dc-rlc-native-licensing-grid-20261222.html').read_text(encoding='utf8')
        with sync_playwright() as p, p.chromium.launch(headless=True) as browser:
            context = browser.new_context()
            context.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html',body=html)
                          if route.request.url==dc.SEARCH else route.abort())
            page = context.new_page();page.goto(dc.SEARCH)
            count = page.evaluate(step,dict(phase='grid-count'))
            self.assertEqual(count['counts'],{'Business Results':444728,'Licensing Results':3})
            parsed = page.evaluate(step,dict(phase='licensing',query='RLC',operation='discover',expectedCount=3))
            self.assertTrue(parsed['complete'])
            self.assertEqual(parsed['rendered'],FIXTURE['rendered'])


if __name__=='__main__':
    unittest.main()
