"""Replay three real unissued panels through the complete capture adapter."""
import ast,hashlib,json,os,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,MagicMock,patch
import registry_snapshot_server as m
from deployment import source_visual_adapters as visual,state_snapshots as ss

ROOT=Path(__file__).parent/'fixtures/ca-unissued-20261223'

class UnissuedCapture(unittest.TestCase):
 def test_original_unissued_records_do_not_wait_for_nonexistent_issued_dates(self):
  cases=json.loads((ROOT/'sources.json').read_bytes())['cases']
  self.assertEqual(len({c['ein'] for c in cases}),3)
  capture=visual.capture_selected_ca_source
  if os.getenv('CC_CA_VISUAL_SOURCE'):
   tree=ast.parse(Path(os.environ['CC_CA_VISUAL_SOURCE']).read_text(encoding='utf-8-sig'))
   node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='capture_selected_ca_source')
   scope=dict(vars(visual));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-capture','exec'),scope)
   capture=scope['capture_selected_ca_source']
  for c in cases:
   with self.subTest(ein=c['ein']):
    blobs={}
    for key,value in c['files'].items():
     raw=(ROOT/value['path']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),value['sha256']);blobs[key]=raw
    entity=json.loads(blobs['entity.json'])[0];regs=json.loads(blobs['registrations.json'])
    with patch.object(m.checker,'ca_evoke_entity_search_by_ein',return_value=[entity]),patch.object(m.checker,'ca_evoke_registrations_for_entity',return_value=regs):
     result=m.checker.search_ca(None,m.checker.Organization(c['name'],c['ein']))
    self.assertEqual(result.status,'Not Registered');self.assertTrue(result.success)
    run=ss.CaptureRun(c['name'],c['ein'],'CA');visual.remember_ca_selected(run,result)
    hint=run.source_detail_hints[result.matched_registry_identifier];self.assertEqual(hint['url'],c['source_url'])
    page=Mock(url=hint['url']);page.goto.return_value=SimpleNamespace(status=200)
    page.inner_text.return_value=blobs['source.txt'].decode();page.screenshot.return_value=blobs['source.jpg']
    def locator(label,**kwargs):
     if label in {'Initial Registration Date','Current Expiration Date'}:raise AssertionError('An unissued date was requested')
     return Mock()
    page.get_by_text.side_effect=locator
    panel=page.locator.return_value.filter.return_value;panel.count.return_value=1
    panel.bounding_box.return_value=dict(x=290,y=175,width=1275,height=575)
    context=Mock();context.new_page.return_value=page;browser=Mock();browser.new_context.return_value=context
    master=Mock();master.checker.sync_playwright.return_value=MagicMock();master.launch_lookup_browser.return_value=browser;master.BROWSER_USER_AGENT='local-transport-double'
    data=vars(result)|{'ein':c['ein'],'organization_name':c['name']}
    capture(master,data,run,time.monotonic()+35)
    self.assertEqual(run.visual_adapter_facts[-1]['outcome'],'captured',run.visual_adapter_facts)
    self.assertEqual(len(run.documents),1);self.assertEqual(run.documents[0][1],blobs['source.jpg'])
    asset=run.finish(data)['_worker_source_archives'][0]
    self.assertEqual(asset['identifier'],entity['id']);self.assertEqual(asset['source_url'],c['source_url'])

if __name__=='__main__':unittest.main()
