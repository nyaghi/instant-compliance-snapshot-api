"""Exercise the ND content script and its request binding in an unpacked QA extension."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from playwright.sync_api import sync_playwright
from deployment.nd_browser import SOURCE
from testing.test_nd_browser_form import HTML

SCRIPTS = Path(__file__).resolve().parents[1] / 'deployment/staging_connector'
ENDPOINT = 'https://firststop.sos.nd.gov/api/Records/charitablesearch'
FIXTURE = HTML.replace('input.disabled=true;output.replaceChildren();', """
  input.disabled=true;output.replaceChildren();
  await fetch('/api/Records/charitablesearch',{method:'POST',body:JSON.stringify({
    SEARCH_VALUE:input.value,STARTS_WITH_YN:false,ACTIVE_ONLY_YN:document.querySelector('[type=checkbox]').checked})});
""").replace("onclick=()=>{\n  if(button", "onclick=async()=>{\n  if(button")

class FirstStopWire(unittest.TestCase):
    def test_filter_receipt_from_inactive_tab(self):
        with TemporaryDirectory() as temp, sync_playwright() as pw:
            folder=Path(temp)/'extension'
            folder.mkdir()
            manifest={'name':'Local FirstStop integration test','version':'1','manifest_version':3,
                      'permissions':['debugger','tabs'],'host_permissions':[SOURCE.split('/search')[0]+'/*'],
                      'background':{'service_worker':'test-worker.js'},
                      'content_scripts':[{'matches':[SOURCE],'js':['registry-nd.js']}]}
            (folder/'manifest.json').write_text(json.dumps(manifest))
            for filename in ('registry-worker.js','registry-nd.js'):
                (folder/filename).write_bytes((SCRIPTS/filename).read_bytes())
            (folder/'test-worker.js').write_text("""importScripts('registry-worker.js');
const owned=new Set();const isActive=()=>true;
registryMessage=(job,message)=>chrome.tabs.sendMessage(job.tab,message,{frameId:0});
self.runCase=async(name)=>{
  const tab=(await chrome.tabs.query({url:'https://firststop.sos.nd.gov/search/charitable'}))[0];owned.add(tab.id);
  const job={tab:tab.id,pending:'test',activeExpiresAt:Date.now()+3500};
  return firststopSearch(job,{state:'ND',operation:'search',name});
};""")
            ctx=pw.chromium.launch_persistent_context(str(Path(temp)/'profile'),channel='chromium',headless=True,
                args=['--disable-extensions-except='+str(folder),'--load-extension='+str(folder)])
            try:
                ctx.route('https://firststop.sos.nd.gov/**',lambda route:route.fulfill(
                    body='{}' if route.request.url==ENDPOINT else FIXTURE,
                    content_type='application/json' if route.request.url==ENDPOINT else 'text/html'))
                sw=ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event('serviceworker')
                src=ctx.new_page();src.goto(SOURCE);other=ctx.new_page();other.bring_to_front()
                roster_path=os.environ.get('CC_ND_QA_ROSTER')
                names=([r['name'] for r in json.loads(Path(roster_path).read_bytes())] if roster_path else ['Marist University'])
                for full_name in names+['Registered Control']:
                    name=full_name[:49].rstrip()
                    reply=sw.evaluate('name=>runCase(name)',name)
                    self.assertTrue(reply['ok'])
                    data=reply['evidence']
                    self.assertEqual(data['term'],name)
                    self.assertIs(data['contains'],True)
                    self.assertIs(data['active_only'],False)
                    self.assertEqual(data['total'],int(name=='Registered Control'))
                src.locator('input[type=checkbox]').check();other.bring_to_front()
                self.assertFalse(sw.evaluate("()=>runCase('Marist University').then(()=>true,()=>false)"))
                # A fresh attach after rejection must succeed. Playwright also
                # observes this test tab, so getTargets().attached is ambiguous.
                sw.evaluate("""async()=>{const target={tabId:[...owned][0]};
                    await chrome.debugger.attach(target,'1.3');await chrome.debugger.detach(target)}""")
            finally:
                ctx.close()
