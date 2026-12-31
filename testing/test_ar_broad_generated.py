"""Three actual oversized-query failures; supplemental planner guards separate."""
import ast, hashlib, json, os, re, subprocess, unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import registry_snapshot_server as m
from deployment.state_snapshots import CaptureRun

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/ar-broad-generated-20261226'

def local_prior_source(ref='2d04e87511f646d3e4cbba3276ab77afd647c161'):
    # This is a local object read, independent of injected authentication config.
    env={k:v for k,v in os.environ.items()if not k.startswith('GIT_CONFIG_')}
    return subprocess.check_output(['git','show',ref+':registry_snapshot_server.py'],cwd=ROOT,env=env).decode('utf8')

class BroadGenerated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
        cls.browser=cls.pw.chromium.launch(headless=True,executable_path=str(chrome) if chrome.exists() else None,proxy={'server':'http://127.0.0.1:9'})
        source=local_prior_source()
        node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name=='ar_reviewed_search_plan')
        env=dict(vars(m));exec(compile(ast.Module(body=[node],type_ignores=[]),'<deployed-ABX-plan>','exec'),env)
        cls.old=staticmethod(env['ar_reviewed_search_plan'])
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.pw.stop()
    def lookup(self,case,prior=False):
        inputs={x['query']:x for x in case['queries']};missing=[];used=[]
        ctx=self.browser.new_context()
        def route(r):
            if r.request.resource_type!='document'or urlsplit(r.request.url).hostname!='sos-corp-search.ark.org':r.abort();return
            term=parse_qs(urlsplit(r.request.url).query).get('name',[''])[0]
            if not term:raw=(FIX/'supporting-search-form.html').read_bytes()
            elif term not in inputs:missing.append(term);r.abort();return
            else:
                item=inputs[term];raw=(FIX/item['file']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(),item['sha256']);used.append(term)
            r.fulfill(status=200,content_type='text/html',headers={'Content-Security-Policy':"script-src 'none';connect-src 'none'"},body=raw)
        ctx.route('**/*',route);page=ctx.new_page()
        token=m.REVIEWED_NAME_CONTEXT.set({case['ein']:tuple(case['aliases'])})
        try:
            with CaptureRun(case['name'],case['ein'],'AR'),patch.object(m,'CAPTURE_EVIDENCE_SCREENSHOTS',False),patch.object(m,'initial_source_call',side_effect=lambda state,fn,*a,**k:fn(*a,**k)),patch.object(m,'identity_fetch',side_effect=OSError('Auxiliary transport unavailable in offline source replay')):
                if prior:
                    with patch.object(m,'ar_reviewed_search_plan',new=self.old):result=m.search_ar_precise(page,m.checker.Organization(case['name'],case['ein']))
                else:result=m.search_ar_precise(page,m.checker.Organization(case['name'],case['ein']))
        finally:m.REVIEWED_NAME_CONTEXT.reset(token);ctx.close()
        self.assertFalse(missing,missing)
        return result,used
    def test_three_real_failures_before_and_after(self):
        cases=json.loads((FIX/'manifest.json').read_text(encoding='utf8'))['cases']
        self.assertEqual(len({x['ein']for x in cases}),3)
        for case in cases:
            with self.subTest(ein=case['ein']):
                before,old=self.lookup(case,True);after,new=self.lookup(case)
                self.assertFalse(before.success);self.assertEqual(before.status_reason,'AR_REQUIRED_SEARCH_INCOMPLETE')
                self.assertTrue(after.success);self.assertEqual(after.status,m.checker.STATUS_NOT_REGISTERED)
                self.assertTrue(set(old)&{'Public','Research','Family','Health'})
                self.assertFalse(set(new)&{'Public','Research','Family','Health'})
                self.assertTrue(new)
    def test_literal_one_word_identities_remain_required(self):
        # Supplemental inputs, never organization/source coverage credit.
        for word in ['Public','Research','Family','Health']:
            for name in [word,word+' Foundation, Inc.']:
                with self.subTest(name=name):
                    org=m.checker.Organization(name,'123456789')
                    plan,_=m.ar_reviewed_search_plan(org,[word])
                    self.assertIn(word,plan)
        org=m.checker.Organization('Resilient Coders, Inc.','123456789')
        plan,_=m.ar_reviewed_search_plan(org,['Resilient','Coders'])
        self.assertIn('Resilient',plan);self.assertIn('Coders',plan)
    def test_ar_runtime_change_is_only_the_retrieval_plan(self):
        # Keep ABX for the historical behavior regressions above. The release
        # scope guard compares this candidate with the currently deployed build.
        old=ast.parse(local_prior_source('99837025c0e212ea27f17f47f2e2a74fce54a36c'))
        new=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        a={n.name:ast.dump(n)for n in old.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        b={n.name:ast.dump(n)for n in new.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        # Scope this permanent guard to Arkansas; unrelated later-state fixes
        # need their own release diff review rather than freezing the master.
        ar_names={k for k in a if k.startswith(('ar_', 'search_ar'))}
        self.assertEqual(ar_names,{k for k in b if k.startswith(('ar_', 'search_ar'))})
        self.assertEqual({k for k in ar_names if a[k]!=b[k]},{'ar_reviewed_search_plan'})

if __name__=='__main__':unittest.main()
