"""Original overlimit source bodies; adverse mutations and clocks are synthetic."""
import copy,gzip,hashlib,json,socket,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import dc_boss_discovery as d
from testing.test_dc_boss_discovery import scope,searches,FIELDS,ADDRESS

ROOT=Path(__file__).parent/'fixtures/dc-overbroad-alias-20261228'
CASES=json.loads((ROOT/'CASES.json').read_text(encoding='utf8'))['cases']
def body(entry):
    raw=gzip.decompress((ROOT/entry['file']).read_bytes())
    assert hashlib.sha256(raw).hexdigest()==entry['sha256']
    return json.loads(raw)
def rows(entry):
    value=body(entry)
    if entry.get('receipt'):return value['rows']
    return [{**{k:r[k] for k in FIELDS},'licenseeAddress':{k:r['licenseeAddress'].get(k) for k in ADDRESS}}
            for r in value['data']['licensingResults']]
def original_outcome(case):
    s=scope(case['organization'],case['ein'],case['terms']);s['alternate_names']=[case['alias']]
    out=searches(s,[]);now=time.time()
    for receipt,entry in zip(out['receipts'],case['searches']):
        if entry['term']==case['alias']:
            broad=body(entry);values=rows(case['exact'])
            receipt.update(comparison='Exact Match',submitted_at=now-.2,completed_at=now,
                narrowing=dict(kind='overbroad-short-alias-exact-v1',comparison='Contains',http_status=200,
                    counts={'Business Results':len(broad['data']['businessResults']),'Licensing Results':len(broad['data']['licensingResults'])},
                    submitted_at=now-.8,completed_at=now-.4))
        else:values=rows(entry)
        receipt.update(rows=values,count=len(values))
    return s,out

class OverbroadAlias(unittest.TestCase):
    def setUp(self):
        p=patch.object(socket.socket,'connect',side_effect=AssertionError('Offline source replay'));p.start();self.addCleanup(p.stop)
        p=patch.object(m,'NY_CONNECTOR_SIGNING_KEY','offline-only-not-valid-in-deployment'*3);p.start();self.addCleanup(p.stop)

    def test_original_compressed_and_decompressed_source_integrity(self):
        for item in json.loads((ROOT/'PROVENANCE.json').read_text(encoding='utf8'))['files']:
            compressed=(ROOT/item['file']).read_bytes();raw=gzip.decompress(compressed)
            self.assertEqual(hashlib.sha256(compressed).hexdigest(),item['compressed_sha256'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(),item['original_sha256'])
            self.assertEqual(len(raw),item['original_bytes'])

    def test_three_source_bound_cases_preserve_all_complete_full_name_searches(self):
        for case in CASES:
            with self.subTest(ein=case['ein']):
                s,out=original_outcome(case);retained,targets=d.searches(s,out,master=m)
                self.assertEqual([r['term'] for r in retained],case['terms'])
                narrow=next(r for r in retained if r['term']==case['alias'])
                self.assertEqual(narrow['rows'],[])
                self.assertGreater(narrow['narrowing']['counts']['Licensing Results'],5000)
                note=m.dc_boss_narrowed_search_note(retained)
                self.assertIn('not fully inspected',note)
                if case['alias']=='AU':
                    self.assertEqual({r['licenseNumber'] for r in targets},{v['identifier'] for v in case['details']})
                    for row in targets:
                        f=next(v for v in case['details'] if v['identifier']==row['licenseNumber'])
                        fields=d.detail_fields(row,dict(url=next(iter(d.DETAILS)),public_text=(ROOT/f['text']).read_text(encoding='utf8')))
                        self.assertTrue(fields['License Status'])
                else:self.assertEqual(targets,[])

    def test_unbound_narrowing_never_manufactures_a_negative(self):
        mutations=[lambda r:r.pop('narrowing'),lambda r:r.update(comparison='Contains'),
            lambda r:r['narrowing'].update(comparison='Exact Match'),lambda r:r['narrowing'].update(http_status=503),
            lambda r:r['narrowing']['counts'].update({'Licensing Results':5000}),
            lambda r:r['narrowing']['counts'].update({'Business Results':True}),
            lambda r:r['narrowing'].update(completed_at=r['submitted_at']+1),
            lambda r:r['narrowing'].update(submitted_at=float('nan')),
            lambda r:r.update(cache_recovery={}),lambda r:r.update(term='OTHER')]
        for mutate in mutations:
            s,out=original_outcome(CASES[1]);r=out['receipts'][2];mutate(r)
            with self.subTest(mutation=mutate),self.assertRaises(ValueError):d.searches(s,out)
        s,out=original_outcome(CASES[1]);out['receipts'].pop()
        with self.assertRaises(ValueError):d.searches(s,out)
        s,out=original_outcome(CASES[1]);s['terms']=['BU'];out['receipts']=[out['receipts'][2]];out['request']=d.request(s,'discover',terms=s['terms'])
        with self.assertRaises(ValueError):d.searches(s,out)

class NativeNarrowing(unittest.TestCase):
    def test_native_radio_transition_and_exact_empty_grid_with_original_responses(self):
        from playwright.sync_api import sync_playwright
        from testing.test_dc_boss_discovery_browser import SOURCE
        import subprocess
        step=subprocess.check_output(['node','-e',"process.stdout.write(require('./deployment/staging_connector/dc-boss-discovery.js').pageStep.toString())"],text=True,encoding='utf8')
        with sync_playwright()as p,p.chromium.launch(headless=True)as browser:
            for case in CASES:
                wide=body(next(v for v in case['searches']if v['term']==case['alias']));exact=body(case['exact']);requests=[]
                html=SOURCE.replace('<button role="tab" id="licenseTab"',f'<button role="tab">Business Results ({len(wide["data"]["businessResults"])})</button><button role="tab" id="licenseTab"')
                context=browser.new_context()
                def route(r):
                    if r.request.url==d.SEARCH:return r.fulfill(status=200,content_type='text/html',body=html)
                    if r.request.url=='https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details':
                        if r.request.method=='OPTIONS':return r.fulfill(status=204,headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Content-Type'})
                        query=r.request.post_data_json;requests.append(query)
                        return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*'},json=exact if query['matchType']=='Exact'else wide)
                    return r.abort()
                context.route('**/*',route);page=context.new_page();page.goto(d.SEARCH)
                for exact_name in [False,True]:
                    args=dict(query=case['alias'],operation='discover',exactName=exact_name)
                    self.assertEqual(page.evaluate(step,dict(phase='fill',**args)),{'next':'submit'})
                    self.assertEqual(page.evaluate(step,dict(phase='submit',**args)),{'next':'response'})
                    page.locator('#progress').wait_for(state='hidden',timeout=10000)
                    expected=0 if exact_name else len(wide['data']['licensingResults'])
                    page.wait_for_function("count => document.getElementById('licenseTab').innerText === 'Licensing Results\\n('+count+')' && document.getElementById('progress').hidden",arg=expected,timeout=15000)
                    if not exact_name:
                        observed=page.evaluate(step,dict(phase='narrowing-count',**args))
                        self.assertIn('counts',observed,observed)
                        self.assertEqual(observed['counts']['Licensing Results'],len(wide['data']['licensingResults']))
                        page.locator('#searchValue_no_autofill_1').fill('CHANGED')
                        self.assertEqual(page.evaluate(step,dict(phase='narrowing-count',**args))['error'],'source_filter_changed')
                    else:
                        for unused in range(3):
                            parsed=page.evaluate(step,dict(phase='licensing',expectedCount=0,**args))
                            if parsed.get('complete'):break
                        self.assertTrue(parsed['complete']);self.assertEqual(parsed['count'],0)
                self.assertEqual([q['matchType']for q in requests],['Contains','Exact'])
                self.assertEqual([q['searchValue']for q in requests],[case['alias'],case['alias']])
                context.close()


if __name__=='__main__':unittest.main()
