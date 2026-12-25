"""Literal dates from three independently captured rows across signed decisions."""
import ast,copy,hashlib,json,subprocess,unittest
from pathlib import Path
from unittest.mock import patch
from bs4 import BeautifulSoup
import registry_snapshot_server as m
ROOT=Path(__file__).parent/'fixtures/ar-signed-dates-20261225'
def old_resolver():
 text=subprocess.check_output(['git','show','30e224b:registry_snapshot_server.py'],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='resolve_identity_review');scope=dict(vars(m));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-signed-date-transfer','exec'),scope);return scope['resolve_identity_review']
def prepared(c,change=None):
 data={'ein':c['ein'],'organization_name':c['name'],'state':'AR','status':'Unable to Confirm','success':False,'comments':'Source record identity requires confirmation.','source_url':m.AR_SEARCH_URL,'evidence_url':'','registration_date':'','registration_date_type':'','registration_date_source_label':'','registration_date_source_url':'','registration_date_note':'','computed_due_date':''}
 row={**c['record'],'status':c['record']['interpreted_status'],'_identity_outcome':'possible',**(change or{})};m.attach_identity_review(data,{'records':[row],'search_complete':c['search_complete'],'freshness':''});return data
class ARSignedDates(unittest.TestCase):
 def setUp(self):
  self.stack=__import__('contextlib').ExitStack();self.stack.enter_context(patch.object(m,'APP_VERSION','2026.09.29.2-source-date-test-staging'));self.stack.enter_context(patch.object(m,'NY_CONNECTOR_SIGNING_KEY','local-only-source-date-regression-key-'*3));self.stack.enter_context(patch.object(m,'trial_identity',return_value=None));self.stack.enter_context(patch.object(m,'log_event'));self.stack.enter_context(patch.object(m,'public_profile_for_ein',return_value={}));self.stack.enter_context(patch.object(m,'identity_fetch',side_effect=AssertionError('No network in date regression')))
 def tearDown(self):self.stack.close()
 def test_three_original_dates_prior_missing_accept_retains_reject_undo_clear(self):
  cases=json.loads((ROOT/'receipts.json').read_bytes());self.assertEqual(len({c['ein']for c in cases}),3);old=old_resolver()
  for c in cases:
   for field in ['html','png']:self.assertEqual(hashlib.sha256((ROOT/c[field]).read_bytes()).hexdigest(),c[field+'_sha256'])
   soup=BeautifulSoup((ROOT/c['html']).read_bytes(),'html.parser');rows=[[td.get_text(' ',strip=True)for td in tr.select('td')]for tr in soup.select('table tbody tr')];self.assertTrue(any(len(r)>=4 and r[0]==c['record']['name']and r[3]==c['record']['initial']for r in rows))
   original=prepared(c);view=original['identity_review'];payload={'state':'AR','ein':c['ein'],'candidate_id':view['candidates'][0]['id'],'token':view['token'],'action':'accept'}
   before=old(payload,'','');self.assertEqual(before.get('registration_date',''),'')
   accepted=m.resolve_identity_review(payload,'','');self.assertEqual(accepted['status'],c['record']['interpreted_status']);self.assertEqual(accepted['registration_date'],c['record']['initial']);self.assertEqual(accepted['registration_date_type'],'registry_registration_date');self.assertEqual(accepted['registration_date_source_label'],'Registration Date');self.assertEqual(accepted['registration_date_source_url'],c['record']['url']);self.assertFalse(accepted['computed_due_date']);self.assertIn('does not specify',accepted['registration_date_note'])
   rejected=m.resolve_identity_review({**payload,'action':'reject'},'','');self.assertEqual(rejected.get('registration_date',''),'');self.assertEqual(rejected['status'],'Not Registered'if c['search_complete']else'Unable to Confirm')
   undone=m.resolve_identity_review({**payload,'action':'clear','token':accepted['identity_review']['token']},'','');self.assertEqual(undone.get('registration_date',''),'');self.assertFalse(undone['success'])
 def test_missing_invalid_or_foreign_source_date_is_not_supplied(self):
  c=json.loads((ROOT/'receipts.json').read_bytes())[0]
  # Mutations are supplemental controls only, never independent organizations.
  for change in [{'initial':''},{'initial':'2026-02-30'},{'initial':'2010'},{'url':'https://example.org/charity/results?name=example'}]:
   data=prepared(c,change);review=data['identity_review'];accepted=m.resolve_identity_review({'state':'AR','ein':c['ein'],'candidate_id':review['candidates'][0]['id'],'token':review['token'],'action':'accept'},'','');self.assertEqual(accepted.get('registration_date',''),'');self.assertFalse(accepted.get('computed_due_date'))
if __name__=='__main__':unittest.main()
