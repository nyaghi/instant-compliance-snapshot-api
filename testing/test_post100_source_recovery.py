"""Supplemental deadline/freshness controls, never organization-count credit."""
import ast,json,subprocess,tempfile,types,unittest,hashlib
from pathlib import Path
from unittest.mock import Mock,patch
import registry_snapshot_server as master
from deployment.runtime_build import build_identity

class SourceRecoveryControls(unittest.TestCase):
 def test_optional_hawaii_period_timeout_keeps_uncertainty_inside_thirty_seconds(self):
  page=types.SimpleNamespace(url='https://charity.ehawaii.gov/charity/123456789/details.html',content=lambda:'<div id="irs_2025">Annual return</div>')
  old=subprocess.check_output(['git','show','3334d9d05244d8f61b7081850c2fc70905011ab7:registry_snapshot_server.py']).decode()
  node=next(n for n in ast.parse(old).body if isinstance(n,ast.FunctionDef)and n.name=='hi_public_filing_period')
  namespace=dict(master.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'<prior-source-period>','exec'),namespace)
  prior=types.FunctionType(namespace['hi_public_filing_period'].__code__,master.__dict__)
  observed=[]
  for function,expected in [(prior,(172,180)),(master.hi_public_filing_period,(122,130))]:
   with patch.object(master.time,'monotonic',return_value=100),patch.object(master,'hi_attachment_period',side_effect=master.FilingPeriodReadIncomplete('Original annual-return attachment did not complete'))as attachment,patch.object(master,'irs_period_for_label',return_value={})as irs,patch.object(master,'assumed_calendar_period')as assumed:
    result=function(page,'123456789')
    self.assertTrue(result['period_unconfirmed']);self.assertIn('did not complete',result['period_read_failure']);self.assertNotIn('period_end',result)
    self.assertEqual((attachment.call_args.args[-1],irs.call_args.args[-1]),expected);assumed.assert_not_called();observed.append(result)
  self.assertEqual(observed[0],observed[1],'A smaller optional allowance must not manufacture a filing period')

 def test_expired_kentucky_data_never_starts_full_pdf_acquisition_in_customer_lookup(self):
  with patch.object(master,'weekly_asset',return_value=None),patch.object(master,'load_ky_live_pdf_records',side_effect=AssertionError('No full publication parse during timed lookup'))as download:
   with self.assertRaisesRegex(RuntimeError,'refresh required'):master.load_ky_snapshot_records()
   download.assert_not_called()

 def test_private_worker_build_binds_actual_dataset_bytes(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td);(root/'deployment').mkdir();(root/'registry_snapshot_server.py').write_text('source')
   (root/'deployment/queue_schema.sql').write_text('schema');(root/'source.txt').write_bytes(b'original publication')
   digest=hashlib.sha256(b'original publication').hexdigest()
   (root/'downloadable-state-data.json').write_text(json.dumps(dict(states=dict(KS=dict(downloaded_at='2026-12-29T12:00:00Z',source_date='2026-12-29',record_count=100,assets=[dict(path='source.txt',sha256=digest)])))))
   with patch('deployment.runtime_build.ROOT',root):
    first=build_identity()['downloadable_sources']['KS'];self.assertTrue(first['assets']['source.txt']['matches_manifest'])
    (root/'source.txt').write_bytes(b'changed publication')
    changed=build_identity()['downloadable_sources']['KS'];self.assertFalse(changed['assets']['source.txt']['matches_manifest']);self.assertNotEqual(first['assets'],changed['assets'])

if __name__=='__main__':unittest.main()
