"""Four distinct original state-linked returns that failed the prior reader."""
import json,time,sys,types,hashlib,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import registry_snapshot_server as c
FIX=Path(__file__).parent/'fixtures/hi-scanned-periods-20261228'

class FourOriginalReturns(unittest.TestCase):
 def test_prior_failures_recover_only_the_observed_same_ein_fiscal_period(self):
  manifest=json.loads((FIX/'manifest.json').read_bytes());self.assertEqual(manifest['real_distinct_organizations'],4)
  self.assertEqual(len({case['ein']for case in manifest['cases']}),4)
  for case in manifest['cases']:
   with self.subTest(ein=case['ein']):
    folder=FIX/case['directory'];source=json.loads((folder/'source.json').read_bytes());oracle=source['oracle'];trace=iter(source['ocr_trace']);calls=[]
    self.assertTrue(source['prior_reader_failure_reproduced']);self.assertEqual(hashlib.sha256((folder/'header.png').read_bytes()).hexdigest(),source['header_sha256'])
    def read(kind,picture,**kwargs):
     observed=next(trace);self.assertEqual(observed['kind'],kind);self.assertEqual(observed['size'],list(picture.size));self.assertEqual(observed['options'],kwargs);calls.append(observed);return observed['rows'],None
    with Image.open(folder/'header.png')as picture,patch.dict(sys.modules,{'rapidocr_onnxruntime':types.SimpleNamespace(RapidOCR=lambda **k:None)}),patch.object(c,'IRS_HEADER_TITLE_OCR',lambda picture,**kw:read('title',picture,**kw)),patch.object(c,'IRS_HEADER_OCR',lambda picture,**kw:read('fields',picture,**kw)):
     result=c.irs_scanned_header_period([(0,picture.copy())],oracle['ein'],oracle['tax_year_label'],source['source_url'],time.monotonic()+10,require_complete=True,legacy_heights={0:source['legacy_height']})
    self.assertEqual((result['period_begin'],result['period_end']),(oracle['period_begin'],oracle['period_end']));self.assertEqual(result['ein'],oracle['ein']);self.assertNotIn('period_assumed',result)
    self.assertLessEqual(sum(call['options'].get('use_det')is False for call in calls),2)
    for state in ['HI','KY']:
     row=c.checker.StateResult(oracle['source_name'],oracle['ein'],state,'Current',source['source_url']);c.annotate_irs_based_state_period(row,result)
     self.assertEqual(row.tax_period_evidence['irs_base_due'],oracle['irs_base_due']);self.assertEqual(row.status,oracle['expected_status']);self.assertFalse(row.tax_period_evidence['extension_applied'])

if __name__=='__main__':unittest.main()
