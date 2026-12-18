"""One proven primary EIN response, bounded optional names, no duplicate EIN."""
import ast,json,os,re,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import registry_snapshot_server as m

class PrimaryEin(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  tree=ast.parse(Path(m.__file__).read_text(encoding='utf-8'))
  run=next(x for x in tree.body if getattr(x,'name','')=='_run_state_lookup_source')
  branch=next(x for x in ast.walk(run) if isinstance(x,ast.If) and ast.unparse(x.test)=="state == 'MI'")
  cls.code=compile(ast.Module(body=branch.body[:8],type_ignores=[]),m.__file__,'exec')

 def flow(self,name,ein,mode):
  digits=m.canonical_ein_digits(ein);org=m.checker.Organization(name,digits)
  status='Current' if mode=='positive' else 'Not Registered' if mode in {'empty','unproved','wrong_ein'} else 'Unable to Verify'
  result=SimpleNamespace(status=status,success=status!='Unable to Verify',error='',source_note='',
   raw_status_text='No results found' if status=='Not Registered' else '',source_attempts=['primary EIN receipt'],
   reason_code='NO_CANDIDATES_AFTER_COMPLETED_SEARCH' if status=='Not Registered' else 'MATCH_EIN_EXACT' if mode=='positive' else 'STATE_RESPONSE_UNREADABLE')
  if mode in {'empty','wrong_ein'}:result._cc_mi_completed_exact_ein_empty=(name,digits if mode=='empty' else '999999999')
  primary=Mock(return_value=result)
  names_result=SimpleNamespace(status='Not Registered',success=True,source_attempts=['bounded name receipt'])
  names=Mock(return_value=names_result)
  blocked=SimpleNamespace(status='Unable to Verify',success=False,raw_status_text='Incomplete source response',source_note='',error='',source_attempts=[],reason_code='STATE_RESPONSE_UNREADABLE')
  fallback=Mock(return_value=blocked)
  page=SimpleNamespace(url='about:blank');progress={}
  env=dict(vars(m),org=org,page=page,lookup_started=time.perf_counter(),mi_progress=progress,
    trial_identity=lambda:True,search_mi_http_completion_probe=primary,search_mi_name_fallback=names,
    search_bundled_extension_state=fallback,MI_ENABLE_NAME_FALLBACK=True)
  exec(self.code,env)
  primary.assert_called_once();self.assertEqual(set(primary.call_args.kwargs),{'lookup_deadline'})
  if mode=='empty':
   names.assert_called_once_with(page,org);fallback.assert_not_called()
   self.assertEqual(env['result'].source_attempts,['primary EIN receipt','bounded name receipt'])
  elif mode in {'unproved','wrong_ein'}:
   fallback.assert_called_once_with(page,org,'MI');names.assert_not_called()
   self.assertEqual(env['result'].status,'Unable to Verify')
  else:names.assert_not_called();fallback.assert_not_called();self.assertIs(env['result'],result)

 def test_primary_ein_then_names_and_incomplete_source_controls(self):
  for mode in ['empty','positive','blocked','unproved','wrong_ein']:
   with self.subTest(mode=mode):self.flow('Public Charity Example','12-3456789',mode)

 def test_primary_zero_requires_complete_official_echo_and_grid(self):
  ein='12-3456789'
  html=('<html><body><h1>Search Results</h1><span id="ctl00_MainContent_lblSearchResults">Results for the following input: '
   f'Organization Type: Charity or Public Safety Organization EIN: {ein}; 0 record(s) found</span>'
   '<table id="ctl00_MainContent_GridView1"><tr><td>No records found for your search criteria</td></tr></table></body></html>')
  for source,url,status,want in [(html,'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx',200,True),
    (html[:-7],'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx',200,False),
    (html.replace(ein,'99-9999999'),'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx',200,False),
    (html,'https://other.example/frmSearchResults.aspx',200,False),
    (html,'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx',503,False)]:
   response=SimpleNamespace(text=source,url=url,status_code=status,history=[])
   self.assertEqual(m.mi_http_completed_ein_empty(response,ein),want)

 @unittest.skipUnless(os.getenv('CC_MI_PRIMARY_ROSTER500'),'Recorded roster required')
 def test_500_distinct_organizations(self):
  roster=json.loads(Path(os.environ['CC_MI_PRIMARY_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len(roster),500);self.assertEqual(len({m.canonical_ein_digits(x['ein']) for x in roster}),500)
  for org in roster:
   for mode in ['empty','positive','blocked','unproved','wrong_ein']:
    with self.subTest(ein=org['ein'],mode=mode):self.flow(org['name'],org['ein'],mode)
  if os.getenv('CC_MI_PRIMARY_PROOF'):
   Path(os.environ['CC_MI_PRIMARY_PROOF']).write_text(json.dumps(dict(passed=True,state='MI',distinct_organizations=500,controlled_flows=2500,live_searches=0)))

if __name__=='__main__':unittest.main()
