"""Actual extension, bridge, source DOM navigation proof and UI watchdog; intercepted local source only."""
import json,os,time,unittest,uuid
from pathlib import Path
from testing import test_ok_first_pass as browser_fixture
STATE,FORM=browser_fixture.STATE,browser_fixture.FORM

class AcceptedFinalBrowser(unittest.TestCase):
    def test_third_accepted_response_finishes_without_replaying_completed_searches(self):
        fixture=browser_fixture.OklahomaFirstPass();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.page.wait_for_function("document.documentElement.dataset.ccOkAcceptedFinal==='1'")
        name='Tread Lightly, Inc.';terms=[name,'TREAD LIGHTLY! INCORPORATED','lightly']
        posts=[];begun=time.time()*1000
        def source(route):
            req=route.request
            if req.url!=FORM:return route.abort()
            data=req.post_data or ''
            if req.method=='POST' and 'singlename=' in data:
                from urllib.parse import parse_qs
                term=parse_qs(data)['singlename'][0];posts.append(term)
                delay=12000 if len(posts)==1 else 11000 if len(posts)==2 else 2600
                body=f'<main><template id="result"><p>No records found.</p></template><script>setTimeout(()=>document.querySelector("main").replaceChildren(document.querySelector("#result").content.cloneNode(true)),{delay})</script></main>'
                return route.fulfill(content_type='text/html',body=body)
            if req.method=='POST':
                body='<form method="post"><input name="singlename"><input type="submit" id="q_SearchNameButton" value="Search"></form>'
                if len(posts)==2:
                    # A real cancelled click and explicit notice, followed by
                    # one ordinary retry after the source itself clears it.
                    body+=f'''<p id="notice"></p><script>
                    document.querySelector('form').addEventListener('submit',function decline(e){{
                      e.preventDefault();this.removeEventListener('submit',decline);
                      document.querySelector('#notice').textContent='Please wait for security verification to complete and try again.';
                      setTimeout(()=>document.querySelector('#notice').remove(),Math.max(0,{begun+31700}-Date.now()));
                    }});</script>'''
                return route.fulfill(content_type='text/html',body='<main>'+body+'</main>')
            return fixture.fixture(route)
        fixture.ctx.route(STATE+'/**',source)
        fixture.page.add_script_tag(content=(Path(__file__).resolve().parents[1]/'deployment/ok-first-pass-ui.js').read_text(encoding='utf8'))
        result=fixture.page.evaluate('''async packet=>{
          const trace=[];const started=performance.now();
          const result=await oklahomaMessage('start',packet,undefined,(stage,detail)=>trace.push({stage,...detail}));
          return {result,trace,elapsed:performance.now()-started};
        }''',dict(id=str(uuid.uuid4()),name=name,terms=terms))
        if os.getenv('CC_OK_FINAL_BROWSER_PROOF'):
            Path(os.environ['CC_OK_FINAL_BROWSER_PROOF']+'.attempt.json').write_text(json.dumps(dict(posts=posts,**result),indent=2))
        self.assertEqual(result['result'].get('phase'),'complete',result)
        self.assertEqual(posts,terms)
        self.assertEqual(len(result['result']['receipts']),3)
        final=result['trace'][-1]
        self.assertEqual(final['search_clicks'],2)
        self.assertGreater(final['final_response_read_until_ms'],0)
        self.assertIn('postNavigation_ms',final)
        self.assertGreater(result['elapsed'],33000)
        self.assertLess(result['elapsed'],40000)
        proof=dict(passed=True,actual_Chromium=True,live_registry_queries=0,intercepted_source_POSTs=posts,
                   completed_queries_replayed=0,verification_bypassed=False,**result)
        if os.getenv('CC_OK_FINAL_BROWSER_PROOF'):
            Path(os.environ['CC_OK_FINAL_BROWSER_PROOF']).write_text(json.dumps(proof,indent=2))

if __name__=='__main__':unittest.main(verbosity=2)
