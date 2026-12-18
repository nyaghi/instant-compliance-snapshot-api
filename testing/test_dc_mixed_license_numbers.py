"""Unrelated permit numbers cannot invalidate an otherwise complete charity search."""
import copy,json,os,unittest
from pathlib import Path
from deployment import dc_boss_discovery as d
from testing.test_dc_boss_discovery import row,scope,searches

class MixedLicenses(unittest.TestCase):
 def mixed(self,name):
  rows=[row(name)]
  for index,number in enumerate(['VEB-03486','23CAP-00000029','VSP-01747','1','12','123','8915']):
   other=row('Unrelated Vendor Example');other.update(licenseNumber=number,licenseActivity='Street Vending Business',licenseMultipleActivties=None)
   other['licenseId']=f'11111111-1111-1111-1111-{index:012d}';rows.append(other)
  return rows
 def test_complete_mixed_grid_retained_and_only_charity_inspected(self):
  s=scope();rows=self.mixed(s['name']);receipts,targets=d.searches(s,searches(s,rows))
  self.assertEqual(len(receipts[0]['rows']),8);self.assertEqual(len(targets),1)
  self.assertEqual(targets[0]['licenseNumber'],rows[0]['licenseNumber'])
 def test_alphanumeric_charity_and_unknown_secondary_activity_still_rejected(self):
  for number in ['VEB-03486','1','12','123','8915']:
   for secondary in [False,True]:
    r=self.mixed('Public Charity Example')[1];r['licenseNumber']=number
    if secondary:r['licenseMultipleActivties']=['Charitable Solicitation']
    else:r['licenseActivity']='Charitable Solicitation'
    with self.assertRaises(ValueError):d.search_row(r)
  r=self.mixed('Public Charity Example')[1];r['licenseMultipleActivties']=[{'unknown':'schema'}]
  with self.assertRaises(ValueError):d.search_row(r)
 def test_malformed_permit_or_missing_identity_cannot_complete_grid(self):
  for number in ['', '-----', 'NO-DIGITS', 'a2345', 'VEB--03486', 'VEB-03486\n','X'*33,'<12345>','12345678901234567',' 8915','8915\n','89.15']:
   r=self.mixed('Public Charity Example')[1];r['licenseNumber']=number
   with self.subTest(number=number),self.assertRaises(ValueError):d.search_row(r)
 @unittest.skipUnless(os.getenv('CC_DC_MIXED_ROSTER500'),'Recorded roster required')
 def test_500_distinct_organizations(self):
  roster=json.loads(Path(os.environ['CC_DC_MIXED_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len(roster),500);self.assertEqual(len({x['ein'] for x in roster}),500)
  for org in roster:
   with self.subTest(ein=org['ein']):
    s=scope(org['name'],org['ein']);rows=self.mixed(org['name']);receipts,targets=d.searches(s,searches(s,rows))
    self.assertEqual(len(receipts[0]['rows']),8);self.assertEqual(len(targets),1)
    self.assertEqual(targets[0]['licenseeName'],org['name'])
  if os.getenv('CC_DC_MIXED_PROOF'):
   Path(os.environ['CC_DC_MIXED_PROOF']).write_text(json.dumps(dict(passed=True,state='DC',distinct_organizations=500,controlled_complete_mixed_grids=500,live_searches=0)))
 def test_reported_fifty_row_grid_keeps_legacy_permit_and_only_three_charity_targets(self):
  f=json.loads(Path('testing/fixtures/dc-uso-mixed-grid-20261218.json').read_text(encoding='utf-8'))
  rows=[]
  for i,item in enumerate(f['rows']):
   r=row(item['name']);r.update(licenseNumber=item['identifier'],licenseActivity=item['activity'],licenseMultipleActivties=None)
   r['licenseId']=f'11111111-1111-1111-1111-{i:012d}';rows.append(r)
  s=scope('United Service Organizations Inc.','131610451',terms=['USO'])
  receipts,targets=d.searches(s,searches(s,rows))
  self.assertEqual(len(receipts[0]['rows']),50)
  self.assertEqual({r['licenseNumber'] for r in targets},{'400216000253','66002869','400224000035'})
  self.assertTrue(any(r['identifier']=='8915' for r in receipts[0]['rows']))
  for key in ['count','complete']:
   bad=searches(s,rows);bad['receipts'][0][key]=49 if key=='count' else False
   with self.assertRaises(ValueError):d.searches(s,bad)
if __name__=='__main__':unittest.main()
