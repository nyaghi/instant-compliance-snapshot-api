"""Three independent retired source panels, with original API identity binding."""
import hashlib,json,unittest
from pathlib import Path
from deployment.source_visual_adapters import ca_registration_without_expiration

ROOT=Path(__file__).parent/'fixtures/ca-compact-retired-20261223'

class CompactRetired(unittest.TestCase):
 def test_retired_source_panel_without_expiration(self):
  cases=json.loads((ROOT/'sources.json').read_bytes())['cases']
  self.assertEqual(len({c['organization']['ein'] for c in cases}),3)
  for c in cases:
   with self.subTest(ein=c['organization']['ein']):
    text=(ROOT/c['text_file']).read_text(encoding='utf8')
    self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),c['text_sha256'])
    e,r=c['entity'],c['record'];name=e['entityName'];number=r['registrationNumber']
    identity=(e['entityId'],r['registrationStatus'],r['initialRegistrationDate'])
    self.assertTrue(ca_registration_without_expiration(text,name,number,identity=identity))
    for other in [(identity[0],'Registered',identity[2]),('9999999',*identity[1:]),(*identity[:2],'1900-01-01')]:
     self.assertFalse(ca_registration_without_expiration(text,name,number,identity=other))
    for bad in [text.replace(number,number+'0'),text.replace(name,'Unrelated entity'),text.replace('CHARITABLE ORGANIZATION DETAILS','Current Expiration Date\n01/01/2030\nCHARITABLE ORGANIZATION DETAILS')]:
     self.assertFalse(ca_registration_without_expiration(bad,name,number,identity=identity))

if __name__=='__main__':unittest.main()
