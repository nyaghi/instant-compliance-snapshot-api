"""Isolated AR dependency smoke check and fatal-import classification guard.

No organization or source records are generated or counted by these controls.
"""
import ast,builtins,importlib.metadata,json,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
import registry_snapshot_server as master
from deployment.source_availability import apply
ROOT=Path(__file__).resolve().parents[1]

class ARRuntimeDependencies(unittest.TestCase):
 def test_declared_parser_imports_without_unrelated_site_packages(self):
  declarations=(ROOT/'requirements.txt').read_text(encoding='utf8').splitlines()
  pins={'beautifulsoup4':'4.15.0','soupsieve':'4.1.6','typing-extensions':'4.16.0'}
  for distribution,version in pins.items():self.assertIn(distribution+'=='+version,declarations)
  before=subprocess.run([sys.executable,'-I','-c',"import sys,builtins;sys.path.insert(0,sys.argv[1]);original=builtins.__import__;exec(\"def prior_import(name,*args,**kwargs):\\n if name=='bs4':raise ModuleNotFoundError(\\\"No module named 'bs4'\\\",name='bs4')\\n return original(name,*args,**kwargs)\");builtins.__import__=prior_import;import deployment.ar_returned_rows",str(ROOT)],capture_output=True,text=True)
  self.assertNotEqual(before.returncode,0);self.assertIn("No module named 'bs4'",before.stderr)
  with tempfile.TemporaryDirectory(prefix='cc-ar-declared-deps-')as temporary:
   target=Path(temporary)
   # Copy only the declared parser packages, never the global site-packages.
   for distribution,module in [('beautifulsoup4','bs4'),('soupsieve','soupsieve'),('typing-extensions','typing_extensions.py')]:
    self.assertEqual(importlib.metadata.version(distribution),pins[distribution]);source=Path(importlib.metadata.distribution(distribution).locate_file(module))
    if source.is_dir():shutil.copytree(source,target/module,ignore=shutil.ignore_patterns('__pycache__'))
    else:shutil.copyfile(source,target/module)
   self.assertIn('playwright=='+importlib.metadata.version('playwright'),declarations)
   after=subprocess.run([sys.executable,'-I','-c',"import sys;sys.path[:0]=sys.argv[1:3];import deployment.ar_returned_rows,bs4,soupsieve,typing_extensions;print(bs4.__version__);print(bs4.__file__);print(soupsieve.__file__);print(typing_extensions.__file__)",str(ROOT),str(target)],capture_output=True,text=True)
   self.assertEqual(after.returncode,0,after.stderr);lines=after.stdout.strip().splitlines();self.assertEqual(lines[0],pins['beautifulsoup4']);self.assertEqual(len(lines),4);self.assertTrue(all(Path(path).resolve().is_relative_to(target.resolve())for path in lines[1:]))

 def test_missing_dependency_never_becomes_a_registry_outage(self):
  fixture=ROOT/'testing/fixtures/ar-form-readiness-20261225/hall-live-first-recovery.json';row=json.loads(fixture.read_bytes())[0]
  text=subprocess.check_output(['git','show','f0fb9f4:registry_snapshot_server.py'],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='search_ar_precise');environment=dict(vars(master));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-ar-import-path','exec'),environment)
  original_import=builtins.__import__
  def import_hook(name,*args,**kwargs):
   if name=='deployment.ar_returned_rows':raise ModuleNotFoundError("No module named 'bs4'",name='bs4')
   return original_import(name,*args,**kwargs)
  for lookup,fixed in [(environment['search_ar_precise'],False),(master.search_ar_precise,True)]:
   page=MagicMock();page.url=master.AR_SEARCH_URL;org=master.checker.Organization(row['organization_name'],row['ein']);observed=[]
   with patch.object(master,'known_names_for_ein',return_value=[]),patch.object(master,'ar_reviewed_search_plan',return_value=(['Hall of Giants'],{})),patch.object(master,'ar_wait_for_search_form',return_value=True),patch.object(master,'registry_page_body',return_value='Search'),patch.object(master,'initial_source_call',side_effect=lambda state,fn,*a,**kw:fn(*a,**kw)),patch('builtins.__import__',side_effect=import_hook):
    # Prior function globals use the same explicitly controlled UI boundaries.
    environment.update({name:getattr(master,name)for name in ['known_names_for_ein','ar_reviewed_search_plan','ar_wait_for_search_form','registry_page_body','initial_source_call']})
    result=lookup(page,org,_query_observations=observed)
   self.assertFalse(result.success);page.get_by_role.return_value.click.assert_not_called()
   if fixed:
    self.assertNotIn(result.status,['Site Not Reachable','Not Registered']);self.assertEqual(result.status_reason,'AR_ADAPTER_INITIALIZATION_FAILED');self.assertFalse(apply(vars(result).copy()).get('source_availability'));self.assertEqual(observed[0]['missing_module'],'bs4');self.assertEqual(page.goto.call_count,1)
   else:self.assertEqual(result.status,'Site Not Reachable')

if __name__=='__main__':unittest.main()
