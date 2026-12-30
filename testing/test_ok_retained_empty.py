"""Actual native empty grids: prior failure, MV3 native rewind and fresh result.

All HTTP is fulfilled from dated originals or denied. Perturbations are
supplemental adverse controls, never additional organization credit.
"""
from pathlib import Path
from urllib.parse import parse_qs
import hashlib,json,shutil,subprocess,tempfile,unittest
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/ok-retained-empty-20261229'
SOURCE='https://business.sos.ok.gov/corp/charityInquiryFind.aspx'
OLD='0470b64496102b762141a540bf62d959a7864a98'

class RetainedEmpty(unittest.TestCase):
 def test_actual_empty_pages_require_native_rewind_and_fresh_result(self):
  cases=json.loads((FIX/'source.json').read_bytes())['cases']
  self.assertEqual(len({c['ein'] for c in cases}),3)
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary,sync_playwright() as p:
   for candidate in [False,True]:
    root=Path(temporary)/str(candidate);ext=root/'extension';ext.mkdir(parents=True)
    manifest=json.loads((ROOT/'deployment/staging_connector/manifest.json').read_bytes())
    scripts=[s for s in manifest['content_scripts'] if SOURCE in s['matches']]
    for script in scripts:
     for name in script['js']:
      data=(ROOT/'deployment/staging_connector'/name).read_bytes() if candidate else subprocess.check_output(['git','show',OLD+':deployment/staging_connector/'+name],cwd=ROOT)
      (ext/name).write_bytes(data)
    (ext/'background.js').write_text("chrome.runtime.onMessage.addListener((m,s,r)=>{if(m.action==='ok-first-observer-ready')r(false);});")
    (ext/'manifest.json').write_text(json.dumps(dict(manifest_version=3,name='Offline retained empty source',version='1.0',permissions=['tabs'],host_permissions=['https://business.sos.ok.gov/*'],background={'service_worker':'background.js'},content_scripts=scripts)))
    ctx=p.chromium.launch_persistent_context(str(root/'profile'),headless=True,channel='chromium',args=['--host-resolver-rules=MAP * ~NOTFOUND','--disable-extensions-except='+str(ext),'--load-extension='+str(ext)])
    try:
     sw=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker',timeout=5000)
     for case in cases:
      with self.subTest(candidate=candidate,ein=case['ein']):
       captures=[]
       for entry in case['captures']:
        raw=(FIX/entry['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),entry['sha256']);captures.append(raw)
       posts=[]
       def route(route):
        request=route.request
        if request.url!=SOURCE:return route.abort()
        if request.method=='POST':posts.append(parse_qs(request.post_data or ''))
        route.fulfill(status=200,content_type='text/html',body=captures[1 if posts else 0])
       page=ctx.new_page();page.route('**/*',route);page.goto(SOURCE,wait_until='domcontentloaded');page.wait_for_timeout(100)
       def call(command,**extra):
        return sw.evaluate("async ({url,message})=>{const tabs=await chrome.tabs.query({url});return chrome.tabs.sendMessage(tabs.at(-1).id,message)}",dict(url=SOURCE,message=dict(action='ok-public-form',command=command,term=case['term'],**extra)))
       index=int(page.locator('.AspNet-GridView-Pagination span').inner_text())
       state=call('inspect')
       self.assertEqual(state['phase'],'empty-paged' if candidate else 'waiting')
       if candidate:
        self.assertEqual(state['pagination'],dict(schema=1,index=index))
        self.assertEqual(call('first-page',page=index+1,next=1)['phase'],'empty-paged')
        self.assertEqual(posts,[])
        response=call('first-page',page=index,next=1)
        self.assertEqual(response['phase'],'dispatched')
        page.wait_for_function("!document.querySelector('.AspNet-GridView-Pagination')")
        self.assertEqual(call('inspect')['phase'],'empty')
        self.assertEqual(len(posts),1)
        self.assertIn(posts[0]['__EVENTARGUMENT'][0],['Page$First','Page$1'])
        page.goto(SOURCE,wait_until='domcontentloaded') # route still fresh
        self.assertEqual(call('inspect')['phase'],'empty')
        # Source verification overrides a visible empty label.
        page.evaluate("()=>{const p=document.createElement('p');p.textContent='Please wait for security verification to complete and try again';document.body.append(p)}")
        self.assertEqual(call('inspect')['phase'],'verification')
        self.assertEqual(call('first-page',page=index,next=1)['phase'],'verification')
        # Restore the actual retained result before each adverse perturbation.
        # These controls add no organization/source-condition credit.
        for mutation in [
         "document.querySelector('.AspNet-GridView-Pagination span').textContent='1'",
         "document.querySelector('.AspNet-GridView-Pagination span').textContent='41'",
         "document.querySelector('.AspNet-GridView-Pagination').append(document.querySelector('.AspNet-GridView-Pagination span').cloneNode(true))",
         "document.querySelector('.AspNet-GridView-Pagination a').href=\"javascript:__doPostBack('another$EntityGridView','Page$1')\"",
         "document.querySelector('[id$=_NoResultsLabel]').style.display='none'",
        ]:
         posts.clear();page.goto(SOURCE,wait_until='domcontentloaded');page.evaluate(mutation)
         self.assertEqual(call('inspect')['phase'],'waiting')
         self.assertNotEqual(call('first-page',page=index,next=1)['phase'],'dispatched')
         self.assertEqual(posts,[])
       else:
        self.assertEqual(call('first-page',page=index,next=1)['phase'],'waiting')
        self.assertEqual(posts,[])
       page.close()
    finally:ctx.close()

if __name__=='__main__':unittest.main()
