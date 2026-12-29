"""Three original source transitions; HTTP delivery is modeled and offline."""
import hashlib,json,unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/ok-native-search-reset-20261229'
SOURCE=ROOT/'deployment/staging_connector/ok-search-page.js'
URL='https://business.sos.ok.gov/corp/charityInquiryFind.aspx'

class NativeReset(unittest.TestCase):
 def test_native_cancel_dispatches_the_original_control_and_returns_to_choose(self):
  cases=json.loads((FIX/'source.json').read_bytes())
  self.assertEqual(len({c['ein'] for c in cases}),3)
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True)
   try:
    for case in cases:
     with self.subTest(ein=case['ein']):
      captured={}
      for stage,entry in case['captures'].items():
       raw=(FIX/entry['file']).read_bytes()
       self.assertEqual(hashlib.sha256(raw).hexdigest(),entry['sha256'])
       captured[stage]=json.loads(raw)['html']
      page=browser.new_page();posts=[]
      def route(request):
       req=request.request
       if req.url!=URL:return request.abort()
       stage='native_reset' if req.method=='POST' else 'results'
       if req.method=='POST':posts.append(req.post_data or '')
       request.fulfill(status=200,content_type='text/html',body=captured[stage])
      page.route('**/*',route);page.goto(URL,wait_until='domcontentloaded')
      def attach():
       page.evaluate("window.chrome={runtime:{id:'offline',sendMessage:async()=>false,onMessage:{addListener:fn=>{window.qaRead=fn}}}}")
       page.add_script_tag(content=SOURCE.read_text(encoding='utf8'))
      attach()
      inspect=page.evaluate("new Promise(resolve=>qaRead({action:'ok-public-form',command:'inspect'},{id:'offline'},resolve))")
      self.assertEqual(inspect['phase'],'rows')
      # Supplemental adverse DOM controls, not additional source examples.
      page.evaluate("document.querySelector('[id$=_Button9]').disabled=true")
      blocked=page.evaluate("new Promise(resolve=>qaRead({action:'ok-public-form',command:'reset-search'},{id:'offline'},resolve))")
      self.assertEqual(blocked['phase'],'incomplete');self.assertEqual(posts,[])
      page.evaluate("document.querySelector('[id$=_Button9]').disabled=false")
      foreign=page.evaluate("new Promise(resolve=>{qaRead({action:'ok-public-form',command:'reset-search'},{id:'foreign'},()=>resolve('replied'));resolve('ignored')})")
      self.assertEqual(foreign,'ignored');self.assertEqual(posts,[])
      with page.expect_navigation(wait_until='domcontentloaded'):
       response=page.evaluate("new Promise(resolve=>qaRead({action:'ok-public-form',command:'reset-search'},{id:'offline'},resolve))")
      self.assertEqual(response['phase'],'dispatched')
      self.assertEqual(len(posts),1)
      self.assertIn('Button9=Cancel',posts[0])
      attach()
      ready=page.evaluate("new Promise(resolve=>qaRead({action:'ok-public-form',command:'reset-search'},{id:'offline'},resolve))")
      self.assertEqual(ready['phase'],'choose')
      self.assertEqual(len(posts),1,'An already fresh form must not submit again')
      page.close()
   finally:browser.close()

if __name__=='__main__':unittest.main()
