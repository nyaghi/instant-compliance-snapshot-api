import os,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from deployment import performance_lab as pl

class ControlRecoveryAssets(unittest.TestCase):
 def test_staging_assembled_client_starts_only_the_existing_ok_policy_before_recording_final_result(self):
  with patch.dict(os.environ,{'CE_PERMANENT_STAGING':'1'}),patch.object(pl,'trial_identity',return_value={'permanent_staging':True}),patch.object(pl,'LAB_ORIGIN','https://charityclarity-final-four-29-2.onrender.com'):
   source=pl.lab_asset('/optimized-workflows.js')[0].decode('utf8')
   index=pl.lab_asset('/?collector_layout=duo')[0].decode('utf8')
  self.assertEqual(source.count('result=await recoverOklahomaInRun('),1)
  self.assertIn("if(state==='OK' && mode==='standard' && options.postRun!==true)",source)
  self.assertIn('function createPostRunRecovery(',index)
  self.assertIn('async function recoverOklahomaInRun(',source)
  self.assertIn('finalStatusRetry})});',source)
  first_record=source.index('record(result);\n            settledExternal.add(state);')
  release=source.index('settledExternal.add(state);',first_record)
  recovery=source.index('result=await recoverOklahomaInRun(')
  self.assertLess(first_record,release)
  self.assertLess(release,recovery)
  self.assertIn('Automatic retries are stopped.',index)
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'assembled.cjs';path.write_text(source,encoding='utf8')
   subprocess.run(['node','--check',str(path)],check=True,capture_output=True)
   subprocess.run(['node','--test','testing/test_ok_progressive_client.cjs'],env={**os.environ,'CC_OK_ASSEMBLED':str(path)},check=True,capture_output=True,timeout=15)

if __name__=='__main__':unittest.main()
