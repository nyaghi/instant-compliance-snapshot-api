"""One native empty terminal component; component conflicts stay rejected."""
import copy,hashlib,json,subprocess,types,unittest
from pathlib import Path
from deployment import dc_boss_discovery as dc
ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'testing/fixtures/dc-empty-address-delimiter-20261223'
SOURCE=json.loads((FOLDER/'source.json').read_bytes())

class EmptyDelimiter(unittest.TestCase):
 def test_native_search_and_detail_bind_without_discarding_a_populated_component(self):
  previous=types.ModuleType('previous_dc')
  exec(compile(subprocess.check_output(['git','show','192e52d2a2bf841f420669fac3c6b32369c0fe4e:deployment/dc_boss_discovery.py'],cwd=ROOT),'previous_dc.py','exec'),previous.__dict__)
  payload=dict(url='https://boss.dc.gov/licensing/license-details',public_text=SOURCE['public_text'])
  self.assertEqual(hashlib.sha256((FOLDER/'source.png').read_bytes()).hexdigest(),SOURCE['image_sha256'])
  with self.assertRaisesRegex(ValueError,'differs'):previous.detail_fields(SOURCE['row'],payload)
  fields=dc.detail_fields(SOURCE['row'],payload)
  self.assertEqual(fields['Premise Address'],'529 14th ST NW');self.assertEqual(fields['License Status'],'Active')
  for address in ['529 14th ST NW,Washington','529 14th ST NE','529 14th ST NW,20005']:
   row=copy.deepcopy(SOURCE['row']);row['licenseeAddress']['fullAddress']=address
   with self.assertRaises(ValueError):dc.detail_fields(row,payload)

if __name__=='__main__':unittest.main()
