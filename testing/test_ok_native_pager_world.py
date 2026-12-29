"""Native original pages in real MV3 worlds; all HTTP delivery stays offline."""
from pathlib import Path
from urllib.parse import parse_qs
import hashlib,json,shutil,subprocess,tempfile,unittest
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/ok-native-pager-world-20261229'
SOURCE='https://business.sos.ok.gov/corp/charityInquiryFind.aspx'
OLD='8a158963894287478d14e912485284fd37b5b457'

class NativePagerWorld(unittest.TestCase):
 def test_original_pages_post_and_rewind_only_with_the_native_page_world(self):
  cases=json.loads((FIX/'source.json').read_bytes());self.assertEqual(len({c['ein'] for c in cases}),3)
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary,sync_playwright() as p:
   for candidate in [False,True]:
    root=Path(temporary)/('candidate' if candidate else 'deployed161');ext=root/'extension';ext.mkdir(parents=True)
    manifest=json.loads((ROOT/'deployment/staging_connector/manifest.json').read_bytes()) if candidate else json.loads(subprocess.check_output(['git','show',OLD+':deployment/staging_connector/manifest.json'],cwd=ROOT))
    scripts=[s for s in manifest['content_scripts'] if SOURCE in s['matches']]
    for script in scripts:
     for name in script['js']:
      raw=(ROOT/'deployment/staging_connector'/name).read_bytes() if candidate else subprocess.check_output(['git','show',OLD+':deployment/staging_connector/'+name],cwd=ROOT)
      (ext/name).write_bytes(raw)
    (ext/'background.js').write_text("chrome.runtime.onMessage.addListener((m,s,r)=>{if(m.action==='ok-first-observer-ready')r(false);});")
    (ext/'manifest.json').write_text(json.dumps({'manifest_version':3,'name':'Offline native source contract','version':'1.0','permissions':['tabs'],'host_permissions':['https://business.sos.ok.gov/*'],'background':{'service_worker':'background.js'},'content_scripts':scripts}))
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
        req=route.request
        if req.url!=SOURCE:return route.abort()
        if req.method=='POST':posts.append(parse_qs(req.post_data or ''))
        second=bool(posts and posts[-1].get('__EVENTARGUMENT')==['Page$2'])
        route.fulfill(status=200,content_type='text/html',body=captures[1 if second else 0])
       page=ctx.new_page();page.route('**/*',route);page.goto(SOURCE,wait_until='domcontentloaded');page.wait_for_timeout(100)
       def call(command,from_page,to_page):
        return sw.evaluate("async ({url,command,from_page,to_page})=>{const tabs=await chrome.tabs.query({url});return chrome.tabs.sendMessage(tabs.at(-1).id,{action:'ok-public-form',command,page:from_page,next:to_page});}",dict(url=SOURCE,command=command,from_page=from_page,to_page=to_page))
       response=call('next-page',1,2);page.wait_for_timeout(200)
       self.assertEqual(response['phase'],'dispatched')
       if candidate:
        self.assertEqual(len(posts),1);self.assertEqual(page.locator('.AspNet-GridView-Pagination span').inner_text(),'2')
       else:
        self.assertEqual(posts,[]);self.assertEqual(page.locator('.AspNet-GridView-Pagination span').inner_text(),'1')
        page.get_by_role('link',name='2',exact=True).click();page.wait_for_function("document.querySelector('.AspNet-GridView-Pagination span')?.innerText==='2'")
       count=len(posts);response=call('first-page',2,1);page.wait_for_timeout(200)
       self.assertEqual(response['phase'],'dispatched')
       self.assertEqual(len(posts),count+(1 if candidate else 0))
       self.assertEqual(page.locator('.AspNet-GridView-Pagination span').inner_text(),'1' if candidate else '2')
       if candidate:
        count=len(posts)
        self.assertEqual(page.evaluate("()=>document.dispatchEvent(new CustomEvent('cc-ok-native-pager',{cancelable:true,detail:{from:1,to:3}}))"),True)
        self.assertEqual(len(posts),count,'A skipped page cannot dispatch')
        page.evaluate("()=>{const notice=document.createElement('p');notice.textContent='Please wait for security verification to complete and try again';document.body.append(notice)}")
        self.assertEqual(call('next-page',1,2)['phase'],'verification');self.assertEqual(len(posts),count)
       page.close()
    finally:ctx.close()

 def test_original_duplicate_first_and_page1_links_rewind_the_same_grid(self):
  case=json.loads((FIX/'duplicate-first.json').read_bytes())
  captures=[]
  for entry in case['captures']:
   raw=(FIX/entry['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),entry['sha256']);captures.append(raw)
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary,sync_playwright() as p:
   root=Path(temporary);ext=root/'extension';ext.mkdir()
   manifest=json.loads((ROOT/'deployment/staging_connector/manifest.json').read_bytes())
   scripts=[s for s in manifest['content_scripts'] if SOURCE in s['matches']]
   for script in scripts:
    for name in script['js']:shutil.copy2(ROOT/'deployment/staging_connector'/name,ext/name)
   (ext/'background.js').write_text("chrome.runtime.onMessage.addListener((m,s,r)=>{if(m.action==='ok-first-observer-ready')r(false);});")
   (ext/'manifest.json').write_text(json.dumps({'manifest_version':3,'name':'Offline duplicate native controls','version':'1.0','permissions':['tabs'],'host_permissions':['https://business.sos.ok.gov/*'],'background':{'service_worker':'background.js'},'content_scripts':scripts}))
   ctx=p.chromium.launch_persistent_context(str(root/'profile'),headless=True,channel='chromium',args=['--host-resolver-rules=MAP * ~NOTFOUND','--disable-extensions-except='+str(ext),'--load-extension='+str(ext)])
   try:
    sw=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker',timeout=5000);posts=[]
    def route(route):
     req=route.request
     if req.url!=SOURCE:return route.abort()
     if req.method=='POST':posts.append(parse_qs(req.post_data or ''))
     route.fulfill(status=200,content_type='text/html',body=captures[0 if posts else 1])
    page=ctx.new_page();page.route('**/*',route);page.goto(SOURCE,wait_until='domcontentloaded');page.wait_for_timeout(100)
    self.assertEqual(page.locator('.AspNet-GridView-Pagination span').inner_text(),'11')
    self.assertEqual(page.locator('.AspNet-GridView-Pagination a').evaluate_all("links=>links.filter(a=>/Page\\$(?:First|1)'/.test(a.getAttribute('href'))).length"),2)
    result=sw.evaluate("async url=>{const tabs=await chrome.tabs.query({url});return chrome.tabs.sendMessage(tabs.at(-1).id,{action:'ok-public-form',command:'first-page',page:11,next:1});}",SOURCE)
    self.assertEqual(result['phase'],'dispatched');page.wait_for_function("document.querySelector('.AspNet-GridView-Pagination span')?.innerText==='1'")
    self.assertEqual(len(posts),1);self.assertIn(posts[0]['__EVENTARGUMENT'][0],['Page$First','Page$1'])
   finally:ctx.close()

if __name__=='__main__':unittest.main()
