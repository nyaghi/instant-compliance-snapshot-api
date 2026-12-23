"""A deferred renderer precheck cannot authorize an unusable archived image."""
import base64,hashlib,json,time,unittest
from pathlib import Path
from deployment import state_snapshots as snapshots
from deployment.nv_snapshot_quality import LoadingFrame

ROOT=Path(__file__).resolve().parents[1]
DIRECTORY=ROOT/'testing/fixtures/nv-decoder-stall-20261223'
CASES=json.loads((DIRECTORY/'source.json').read_bytes())['cases']

class MasterImageGuard(unittest.TestCase):
 def asset(self,case,raw):
  return dict(state='NV',ein='123456789',run_id='isolated-original-image-run',kind='image',operation='detail',
   source_url=case['url'],captured_at=time.time(),content=base64.b64encode(raw).decode(),
   organization_name=case['fields']['Entity Name'],record_name=case['fields']['Entity Name'],
   identifier=case['query']['identifier'],public_text=case['public_text'])
 def validate(self,asset):
  return snapshots.validate_asset(asset,ein='123456789',state='NV',run_id='isolated-original-image-run')
 def test_three_original_images_remain_byte_identical_after_authoritative_quality_validation(self):
  for case in CASES:
   raw=(DIRECTORY/case['image']).read_bytes();meta,source=self.validate(self.asset(case,raw))
   self.assertEqual(source,raw);self.assertEqual(meta['source_sha256'],hashlib.sha256(raw).hexdigest())
 def test_all_known_unusable_original_frame_families_still_fail_closed_at_the_master(self):
  for name in ['nv-decoder-spinner-20261216.jpeg','nv-empty-shell-20261215.jpeg','nv-thin-spinner-20261215.jpeg','nv-white-veil-msgift-20261216.jpeg','nv-faded-labels-20261216.jpeg']:
   with self.subTest(name=name),self.assertRaises(LoadingFrame):
    self.validate(self.asset(CASES[0],(ROOT/'testing/fixtures'/name).read_bytes()))
 def test_wrong_owner_and_corrupted_original_bytes_still_fail(self):
  asset=self.asset(CASES[0],(DIRECTORY/CASES[0]['image']).read_bytes())
  for change in [dict(ein='987654321'),dict(state='DC'),dict(run_id='another-owner-run'),dict(content='AAAA')]:
   with self.subTest(change=change),self.assertRaises((ValueError,OSError)):self.validate(asset|change)

if __name__=='__main__':unittest.main()
