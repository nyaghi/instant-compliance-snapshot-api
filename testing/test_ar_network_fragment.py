"""One original AR failure, plus supplemental query/identity boundaries."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit

from playwright.sync_api import sync_playwright
import registry_snapshot_server as m
from deployment.ar_returned_rows import LIMIT
from deployment.state_snapshots import CaptureRun

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/ar-network-fragment-20261231'


def baseline_source():
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
    return subprocess.check_output(['git','show','99837025c0e212ea27f17f47f2e2a74fce54a36c:registry_snapshot_server.py'],
        cwd=ROOT,env=env).decode('utf-8')


class NetworkFragment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case=json.loads((FIX/'manifest.json').read_bytes())
        tree=ast.parse(baseline_source())
        node=next(n for n in tree.body if getattr(n,'name','')=='ar_reviewed_search_plan')
        namespace=dict(vars(m))
        exec(compile(ast.Module(body=[node],type_ignores=[]),'actual-prior-plan','exec'),namespace)
        cls.prior=staticmethod(namespace['ar_reviewed_search_plan'])
        cls.pw=sync_playwright().start()
        cls.browser=cls.pw.chromium.launch(headless=True,channel='chromium',proxy={'server':'http://127.0.0.1:9'})

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop()

    def replay(self,prior=False):
        case=self.case;by_query={x['query']:x for x in case['queries']}
        context=self.browser.new_context();missing=[];used=[]
        def route(r):
            req=r.request;url=urlsplit(req.url)
            if req.resource_type!='document' or url.hostname!='sos-corp-search.ark.org':
                r.abort();return
            query=parse_qs(url.query).get('name',[''])[0]
            item=by_query.get(query) if query else case['form']
            if item is None:missing.append(query);r.abort();return
            raw=(FIX/item['file']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),item['sha256'])
            if query:used.append(query)
            r.fulfill(status=200,content_type='text/html',
                headers={'Content-Security-Policy':"script-src 'none';connect-src 'none'"},body=raw)
        context.route('**/*',route);page=context.new_page()
        token=m.REVIEWED_NAME_CONTEXT.set({case['ein']:tuple(case['aliases'])})
        try:
            with CaptureRun(case['name'],case['ein'],'AR'),\
                 patch.object(m,'CAPTURE_EVIDENCE_SCREENSHOTS',False),\
                 patch.object(m,'initial_source_call',side_effect=lambda state,fn,*a,**k:fn(*a,**k)),\
                 patch.object(m,'identity_fetch',side_effect=OSError('No auxiliary network in original-record replay')):
                if prior:
                    with patch.object(m,'ar_reviewed_search_plan',self.prior):
                        value=m.search_ar_precise(page,m.checker.Organization(case['name'],case['ein']))
                else:value=m.search_ar_precise(page,m.checker.Organization(case['name'],case['ein']))
        finally:
            m.REVIEWED_NAME_CONTEXT.reset(token);context.close()
        self.assertFalse(missing,'Missing original source requests: '+repr(missing))
        return value,used

    def test_original_failure_before_and_after(self):
        before,old=self.replay(True);after,new=self.replay()
        self.assertEqual(before.status_reason,'AR_REQUIRED_SEARCH_INCOMPLETE')
        self.assertFalse(before.success);self.assertIn('Network',old)
        self.assertEqual(after.status,m.checker.STATUS_NOT_REGISTERED)
        self.assertTrue(after.success);self.assertNotIn('Network',new)
        self.assertIn('Nature',new)
        for query in ('Children and Nature Network','CHILDREN & NATURE NETWORK','CNATURENET'):
            self.assertIn(query,new)

    def test_literal_network_identity_and_reviewed_alias_remain_required(self):
        # Synthetic boundary inputs: zero additional source-evidenced organizations.
        for name in ('Network','Network Foundation, Inc.'):
            with self.subTest(name=name):
                plan,_=m.ar_reviewed_search_plan(m.checker.Organization(name,'000000000'),['Network'])
                self.assertIn('Network',plan)
        token=m.REVIEWED_NAME_CONTEXT.set({self.case['ein']:(*self.case['aliases'],'Network')})
        try:
            plan,_=m.ar_reviewed_search_plan(m.checker.Organization(self.case['name'],self.case['ein']),['Network'])
            self.assertIn('Network',plan)
        finally:m.REVIEWED_NAME_CONTEXT.reset(token)

    def test_only_the_ar_retrieval_filter_changes(self):
        before=ast.parse(baseline_source())
        after=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf-8'))
        old=next(n for n in before.body if getattr(n,'name','')=='ar_reviewed_search_plan')
        new=next(n for n in after.body if getattr(n,'name','')=='ar_reviewed_search_plan')
        after.body[after.body.index(new)]=old
        self.assertEqual(ast.dump(before),ast.dump(after))
        self.assertEqual(LIMIT,100)


if __name__=='__main__':unittest.main()
