"""Original same-organization license photos; swapped photos never authorize evidence."""
import ast,base64,hashlib,json,socket,tempfile,time,types,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
from deployment import dc_pixel_binding as binding,state_snapshots as snapshots

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/dc-native-pixel-binding-20261229'
CASES=json.loads((FIX/'source.json').read_bytes())['cases']

def source(case,photo):
 raw=(FIX/photo['image_file']).read_bytes()
 assert hashlib.sha256(raw).hexdigest()==photo['sha256']
 return dict(kind='image',state='DC',ein=case['ein'],run_id='a'*32,
             source_url='https://boss.dc.gov/licensing/license-details',captured_at=time.time(),
             identifier=photo['identifier'],record_name=case['organization'],organization_name=case['organization'],
             public_text=photo['public_text'],content=base64.b64encode(raw).decode())

class PixelBinding(unittest.TestCase):
 def test_original_native_photos_and_same_organization_wrong_license_controls(self):
  self.assertEqual(len({c['ein'] for c in CASES}),3)
  with patch.object(socket.socket,'connect',side_effect=AssertionError('Offline original-source replay')):
   for case in CASES:
    for i,photo in enumerate(case['photos']):
     asset=source(case,photo)
     with self.subTest(ein=case['ein'],identifier=photo['identifier']):
      meta,raw=snapshots.validate_asset(asset,ein=case['ein'],state='DC',run_id='a'*32)
      self.assertEqual(meta['source_sha256'],photo['sha256'])
      self.assertEqual(binding.key(meta['dc_pixel_binding']['printed_fields']['License Number']),photo['identifier'])
      other=case['photos'][1-i];wrong={**asset,'content':source(case,other)['content']}
      with self.assertRaises(binding.PixelBindingError):snapshots.validate_asset(wrong,ein=case['ein'],state='DC',run_id='a'*32)

 def test_reported_wrong_photo_was_accepted_by_deployed_guard_and_is_now_rejected(self):
  text=subprocess.check_output(['git','show','892ea5de71249823a5c4ddb59575b88404712180:deployment/state_snapshots.py'],cwd=ROOT,text=True)
  node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=='validate_asset')
  space=dict(snapshots.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'<deployed archive guard>','exec'),space)
  case=CASES[-1];wrong=source(case,case['photos'][1]);wrong['content']=source(case,case['photos'][0])['content']
  prior_meta,_=space['validate_asset'](wrong,ein=case['ein'],state='DC',run_id='a'*32)
  self.assertEqual(prior_meta['identifier'],'400219000154')
  with tempfile.TemporaryDirectory() as directory:
   store=snapshots.SQLiteStore(str(Path(directory)/'sources.sqlite'))
   with patch.object(store,'save',wraps=store.save) as save:
    with self.assertRaises(binding.PixelBindingError):snapshots.archive(wrong,ein=case['ein'],state='DC',run_id='a'*32,store=store)
    save.assert_not_called()

 def test_invalid_native_panel_is_rejected_without_changing_original_bytes(self):
  asset=source(CASES[-1],CASES[-1]['photos'][1]);original=asset['content']
  for rectangle in [[-1,0,100,100,1280,1600],[0,0,2000,100,1280,1600],[0,0,1,1,float('nan'),1600]]:
   with self.subTest(panel=rectangle),self.assertRaises(binding.PixelBindingError):
    snapshots.validate_asset({**asset,'dc_source_panel':rectangle},ein=asset['ein'],state='DC',run_id='a'*32)
  self.assertEqual(asset['content'],original)

 def test_linked_profile_text_cannot_replace_the_primary_license_fields(self):
  asset=source(CASES[-1],CASES[-1]['photos'][1]);primary=asset['public_text']
  combined={**asset,'public_text':primary+'\nCorporate context: License Information reference',
            'dc_primary_license_text':primary}
  meta,_=snapshots.validate_asset(combined,ein=asset['ein'],state='DC',run_id='a'*32)
  self.assertEqual(binding.key(meta['dc_pixel_binding']['printed_fields']['License Number']),asset['identifier'])
  with self.assertRaises(binding.PixelBindingError):
   snapshots.validate_asset({**combined,'dc_primary_license_text':primary+'unbound'},ein=asset['ein'],state='DC',run_id='a'*32)

if __name__=='__main__':unittest.main()
