"""Original live 95-page failure and three independent native query plans.

Source rows are unchanged. Transport clocks/authentication use explicit offline
seams; these tests are not fresh registry verification or speed measurements.
"""
import ast,base64,copy,hashlib,io,json,socket,subprocess,tempfile,unittest,zlib
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader
import registry_snapshot_server as master
from deployment import ok_first_pass as ok,search_history as history,state_snapshots as ss

ROOT=Path(__file__).resolve().parents[1]
REPORTED=json.loads((ROOT/'testing/fixtures/ok-large-page-history-20261229/reported.json').read_bytes())


def unpack(entry):
    archive=entry['result_pages_archive']
    assert archive['encoding']=='zlib+base64'
    raw=zlib.decompress(base64.b64decode(archive['data'],validate=True))
    assert len(raw)==archive['uncompressed_bytes']
    assert hashlib.sha256(raw).hexdigest()==archive['sha256']
    return json.loads(raw)


class LargePageHistory(unittest.TestCase):
    def test_original_live_failure_then_candidate_signed_result_history_and_pdf(self):
        case=copy.deepcopy(REPORTED);scope=case['scope'];outcome=case['outcome']
        clock=max(p['observed_at'] for r in outcome['receipts'] for p in r['pages'])+1
        prior=ast.parse(subprocess.check_output(['git','show','2e71b388:deployment/ok_first_pass.py'],cwd=ROOT).decode())
        node=next(n for n in prior.body if getattr(n,'name','')=='attach_receipts')
        env=dict(ok.__dict__)
        exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-ok-history.py','exec'),env)
        with tempfile.TemporaryDirectory()as tmp,patch.object(ok.time,'time',return_value=clock),patch.object(socket.socket,'connect',side_effect=AssertionError('Offline source replay only')):
            store=ss.SQLiteStore(Path(tmp)/'history.sqlite')
            with patch.object(ok,'attach_receipts',env['attach_receipts']):
                before=ok.finish(master,scope,outcome,store=store)
            self.assertEqual(before['search_history_capture'],'unavailable')
            self.assertNotIn('search_history_url',before)
            after=ok.finish(master,scope,outcome,store=store)
            self.assertEqual((after['status'],after['reason_code']),(before['status'],before['reason_code']))
            self.assertTrue(after['search_history_url'])
            doc=history.loaded(after['search_history_url'].split('/')[2],store)[1]
            self.assertLessEqual(len(json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode()),150000)
            self.assertEqual([q['returned_rows']for q in doc['queries']],[500,391,500])
            for query,source in zip(doc['queries'],outcome['receipts']):
                self.assertEqual(unpack(query),source['pages'])
                self.assertEqual(query['outcome'],f"All {len(source['pages'])} consecutive result pages read")
            raw=history.render_pdf(doc)
            text='\n'.join(p.extract_text()for p in PdfReader(io.BytesIO(raw)).pages)
            for term in scope['terms']:self.assertIn(term,text)
            self.assertNotIn('Names searched unavailable',text)
            override=ss.STORE_OVERRIDE.set(store)
            try:
                owner=['source-history@example.test','offline-source-history']
                scope['owner']=owner
                with patch.object(master,'NY_CONNECTOR_SIGNING_KEY','offline-signed-history-functional-test-'*3),patch.object(master,'trial_identity',return_value=dict(permanent_staging=True,origin='https://offline.example.test')),patch.object(master,'is_verified_internal_passcode',return_value=True):
                    code,result=master.final_four_connector_request(dict(action='ok-first-finish',email=owner[0],device_id=owner[1],admin_passcode='offline-auth-seam',token=master.identity_review_pack(scope),outcome=outcome),'https://offline.example.test')
                self.assertEqual(code,200)
                self.assertTrue(result['search_history_url'])
                self.assertEqual(result['status'],'Not Registered')
            finally:ss.STORE_OVERRIDE.reset(override)

    def test_three_independent_existing_native_plans_roundtrip_without_losing_rows_or_pages(self):
        plans=json.loads((ROOT/'testing/fixtures/ok-consecutive-pages-20261229/complete-plans.json').read_bytes())
        self.assertEqual(len({p['ein']for p in plans}),3)
        for plan in plans:
            clock=1800000000;receipts=[]
            for term in plan['terms']:
                pages=copy.deepcopy(term['pages'])
                for page in pages:clock+=.01;page['observed_at']=clock
                rows=[r for page in pages for r in page['rows']]
                receipt=dict(term=term['term'],phase='rows',rows=rows,assisted=False,paged=len(pages)>1)
                if len(pages)>1:receipt.update(pagination_schema=1,pages=pages)
                receipts.append(receipt)
            scope=dict(kind='ok-first-pass-v1',id='offline-own-native-pages',ein=plan['ein'],name=plan['name'],terms=[r['term']for r in receipts],alternate_names=[],issued=1800000000,expires=1800000600,first_page_limit=3)
            with self.subTest(ein=plan['ein']),tempfile.TemporaryDirectory()as tmp,patch.object(ok.time,'time',return_value=clock+1):
                store=ss.SQLiteStore(Path(tmp)/'history.sqlite');result=ok.finish(master,scope,dict(phase='complete',receipts=receipts),store=store)
                self.assertEqual(result['status'],'Not Registered')
                doc=history.loaded(result['search_history_url'].split('/')[2],store)[1]
                for query,source in zip(doc['queries'],receipts):
                    self.assertEqual(query['returned_rows'],len(source['rows']))
                    if source.get('pages'):self.assertEqual(unpack(query),source['pages'])

    def test_reported_large_search_still_rejects_missing_changed_and_unfinished_pages(self):
        for mode in ['missing','changed','unfinished']:
            scope=REPORTED['scope'];outcome=copy.deepcopy(REPORTED['outcome'])
            receipt=outcome['receipts'][0]
            clock=max(p['observed_at']for r in outcome['receipts']for p in r['pages'])+1
            if mode=='missing':receipt['pages'].pop(2)
            elif mode=='changed':receipt['pages'][2]['rows'][0]['id']='999999999'
            else:
                receipt['pages'].pop();receipt['rows']=[r for p in receipt['pages']for r in p['rows']]
            with self.subTest(mode=mode),patch.object(ok.time,'time',return_value=clock):
                if mode=='unfinished':
                    result=ok.finish(master,scope,outcome)
                    self.assertFalse(result['success']);self.assertEqual(result['status'],'Unable to Confirm')
                else:
                    with self.assertRaises(ValueError):ok.finish(master,scope,outcome)


if __name__=='__main__':unittest.main()
