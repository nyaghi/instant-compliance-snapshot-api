"""Keep an observed Oklahoma verification interruption out of identity review."""
import ast
import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from deployment import ok_first_pass, search_history
from deployment.state_snapshots import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT/'testing/fixtures/ok-partial-verification-20261215.json').read_bytes())


def scope(case):
    return dict(kind='ok-first-pass-v1', id=str(uuid.uuid4()), name=case['name'], ein=case['ein'],
                alternate_names=[], terms=[case['name'], case['name']+' alternate', case['name']+' other'],
                first_page_limit=3, issued=time.time()-1)


class VerificationLabel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','efc896a:deployment/ok_first_pass.py'],cwd=ROOT).decode('utf8')
        cls.old_source=source
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='partial_search')
        ns=dict(vars(ok_first_pass))
        exec(compile(ast.Module(body=[node],type_ignores=[]),'before-ok-label','exec'),ns)
        cls.old=staticmethod(ns['partial_search'])

    def setUp(self):
        guard=patch.object(socket.socket,'connect',side_effect=AssertionError('Network forbidden'))
        guard.start();self.addCleanup(guard.stop)

    def test_exact_recorded_partial_path_retains_the_existing_source_failure(self):
        s=scope(FIXTURE);s['terms']=FIXTURE['terms']
        with tempfile.TemporaryDirectory() as tmp:
            store=SQLiteStore(Path(tmp)/'archive.db')
            old=self.old(s,FIXTURE['outcome'],store)
            new=ok_first_pass.finish(None,s,FIXTURE['outcome'],store=store)
            self.assertEqual(old['status'],'Unable to Confirm')
            self.assertEqual(new['status'],'Site Not Reachable')
            self.assertEqual(new['comments'],old['comments'])
            self.assertEqual(new['reason_code'],'OK_SEARCH_INCOMPLETE')
            self.assertFalse(new['success'])
            self.assertEqual(new['source_availability']['signal'],'OK_SEARCH_VERIFICATION_PENDING')
            self.assertFalse(new['source_availability']['terminal'])
            ident=new['search_history_url'].split('/')[2]
            _,doc,_=search_history.loaded(ident,store)
            self.assertTrue(doc['incomplete_search'])
            self.assertEqual([q['query']['name'] for q in doc['queries']],s['terms'][:2])
            self.assertFalse(new.get('matched_registry_identifier'))
            self.assertFalse(new.get('evidence_url'))

    def test_no_query_retry_identity_certificate_or_collector_change(self):
        old=ast.parse(self.old_source);new=ast.parse((ROOT/'deployment/ok_first_pass.py').read_text(encoding='utf8'))
        original=next(n for n in old.body if getattr(n,'name','')=='partial_search')
        for i,n in enumerate(new.body):
            if getattr(n,'name','')=='partial_search':new.body[i]=original
        self.assertEqual(ast.dump(old),ast.dump(new))
        for name in ['registry_snapshot_server.py','deployment/post-run-recovery.js','deployment/ok-first-pass-ui.js',
                     'deployment/staging_connector/ok-first-pass-worker.js','web-staging/identity-review.js',
                     'deployment/performance_lab.py','web-staging/optimized-workflows.js']:
            before=subprocess.check_output(['git','show','efc896a:'+name],cwd=ROOT).decode('utf8').replace('\r\n','\n')
            self.assertEqual((ROOT/name).read_text(encoding='utf8'),before,name)
        before=ast.parse(subprocess.check_output(['git','show','efc896a:deployment/search_history.py'],cwd=ROOT).decode('utf8'))
        after=ast.parse((ROOT/'deployment/search_history.py').read_text(encoding='utf8'))
        original=next(n for n in before.body if getattr(n,'name','')=='incomplete_search_attempts')
        for i,n in enumerate(after.body):
            if getattr(n,'name','')=='incomplete_search_attempts':after.body[i]=original
        self.assertEqual(ast.dump(before),ast.dump(after))

    def test_history_exception_is_only_the_exact_unconfirmed_OK_verification(self):
        value=dict(state='OK',status='Site Not Reachable',status_reason='OK_SEARCH_INCOMPLETE',success=False,
                   source_availability=dict(schema=1,signal='OK_SEARCH_VERIFICATION_PENDING',kind='source_error'))
        self.assertTrue(search_history.incomplete_search_attempts(value))
        for change in [dict(state=s) for s in ['AL','AR','NC','TN','DC','MI']]+[
            dict(success=True),dict(status_reason='OK_FILING_IDENTITY_REVIEW'),dict(matched_registry_identifier='4312345678'),
            dict(matched_registry_name='Selected charity'),dict(confirmation_required=True),dict(identity_review={'candidates':[{}]}),
            dict(source_availability={}),dict(source_availability=[]),dict(source_availability={'schema':1,'kind':'source_error'})]:
            self.assertFalse(search_history.incomplete_search_attempts({**value,**change}))

    def test_incomplete_receipts_and_unrecognized_reasons_still_fail_closed(self):
        s=scope(dict(name='Children and Nature Network',ein='141959018'))
        out=dict(phase='partial',pages=[],term=s['terms'][0],submitted=True,reason='verification')
        bad=[dict(out,submitted=1),dict(out,reason='source says verification'),dict(out,term='foreign term'),
             dict(out,pages=[dict(term='foreign term',phase='empty')]),dict(out,pages=[],submitted=False)]
        with tempfile.TemporaryDirectory() as tmp:
            store=SQLiteStore(Path(tmp)/'archive.db')
            for value in bad:
                with self.assertRaises(ValueError):ok_first_pass.finish(None,s,value,store=store)

    @unittest.skipUnless(os.getenv('CC_OK_ROSTER500'),'Recorded roster required')
    def test_500_distinct_organizations_partial_coverage_and_complete_controls(self):
        cases=json.loads(Path(os.environ['CC_OK_ROSTER500']).read_bytes())
        self.assertEqual(len(cases),500);self.assertEqual(len({x['ein'] for x in cases}),500)
        rows=[];controlled=0
        with tempfile.TemporaryDirectory() as tmp:
            store=SQLiteStore(Path(tmp)/'archive.db')
            for case in cases:
                s=scope(case);published=None
                for n in range(3):
                    for submitted in [False,True]:
                        if not n and not submitted:continue
                        for reason in ['verification','deadline']:
                            pages=[dict(term=t,phase='empty',count=0) for t in s['terms'][:n]]
                            out=dict(phase='partial',pages=pages,term=s['terms'][n],submitted=submitted,reason=reason)
                            result=ok_first_pass.finish(None,s,out,store=store);controlled+=1
                            self.assertEqual(result['ein'],case['ein']);self.assertFalse(result['success'])
                            self.assertEqual(result['status'],'Site Not Reachable' if reason=='verification' else 'Unable to Confirm')
                            self.assertEqual(result.get('source_availability',{}).get('terminal'),False if reason=='verification' else None)
                            self.assertFalse(result.get('matched_registry_identifier'));self.assertFalse(result.get('evidence_url'))
                            ident=result['search_history_url'].split('/')[2];_,doc,_=search_history.loaded(ident,store)
                            self.assertTrue(doc['incomplete_search'])
                            self.assertEqual([q['query']['name'] for q in doc['queries']],s['terms'][:n+submitted])
                            if reason=='verification' and n==1 and submitted:published=result
                receipts=[dict(term=t,phase='empty',rows=[],paged=False,assisted=False) for t in s['terms']]
                complete=ok_first_pass.finish(None,s,dict(phase='complete',receipts=receipts),store=store)
                self.assertEqual(complete['status'],'Not Registered');self.assertTrue(complete['success'])
                self.assertIsNotNone(published);rows.append(published)
        proof=dict(passed=True,state='OK',distinct_organizations=500,controlled_partial_cases=controlled,
                   complete_negative_controls=500,live_searches=0,rows=rows)
        if os.getenv('CC_OK_LABEL_PROOF500'):
            Path(os.environ['CC_OK_LABEL_PROOF500']).write_text(json.dumps(proof,indent=2))


if __name__=='__main__':unittest.main(verbosity=2)
