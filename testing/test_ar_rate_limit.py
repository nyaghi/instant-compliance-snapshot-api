"""Three real rate-limit originals; supplemental UI/clock doubles count zero orgs."""
import ast,hashlib,json,re,subprocess,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.parse import parse_qs,urlsplit
from bs4 import BeautifulSoup
import registry_snapshot_server as master
ROOT=Path(__file__).parent/'fixtures/ar-rate-limit-20261225'
def prior(name):
 text=subprocess.check_output(['git','show','30e224b:registry_snapshot_server.py'],text=True,encoding='utf8');node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name==name);scope=dict(vars(master));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-rate-limit','exec'),scope);return scope[name],scope
class ARRateLimit(unittest.TestCase):
 def test_three_own_original_limit_notices_prior_missed_candidate_detects(self):
  old,_=prior('ar_blocked_source_page');cases=json.loads((ROOT/'receipts.json').read_bytes());self.assertEqual(len({c['ein']for c in cases}),3)
  for c in cases:
   raw=(ROOT/c['file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),c['sha256']);self.assertEqual(c['http_status'],429);soup=BeautifulSoup(raw,'html.parser')
   for tag in soup(['script','style']):tag.decompose()
   body=soup.get_text('\n',strip=True)+'\n'+raw.decode('utf8');self.assertFalse(old(body));self.assertTrue(master.ar_rate_limit_page(body));self.assertTrue(master.ar_blocked_source_page(body))
 def test_rate_notice_stops_before_parser_and_alias_fanout(self):
  for c in json.loads((ROOT/'receipts.json').read_bytes()):
   raw=(ROOT/c['file']).read_bytes();soup=BeautifulSoup(raw,'html.parser')
   for tag in soup(['script','style']):tag.decompose()
   body=soup.get_text('\n',strip=True)+'\n'+raw.decode('utf8');query=parse_qs(urlsplit(c['query_url']).query)['name'][0];page=MagicMock();page.url=c['query_url'];org=master.checker.Organization(c['name'],c['ein'])
   with patch.object(master,'known_names_for_ein',return_value=c['aliases']),patch.object(master,'ar_reviewed_search_plan',return_value=([query,'must not issue'],{})),patch.object(master,'ar_wait_for_search_form',return_value=True),patch.object(master,'registry_page_body',side_effect=['Enter a name',body]),patch.object(master,'initial_source_call',side_effect=lambda state,fn,*a,**kw:fn(*a,**kw)),patch.object(master,'safe_wait_for_network_idle'),patch.object(master,'ar_wait_for_bound_result'),patch.object(master,'ar_result_rows')as parse:
    result=master.search_ar_precise(page,org)
   self.assertEqual(result.status,'Site Not Reachable');self.assertEqual(result.status_reason,'AR_SOURCE_ACCESS_BLOCKED');self.assertFalse(result.success);self.assertTrue(result._cc_ar_rate_limited);self.assertEqual(page.goto.call_count,1);self.assertEqual(page.get_by_role.return_value.click.call_count,1);self.assertEqual(result.queries_completed,[]);parse.assert_not_called()
 def test_explicit_rate_refusal_avoids_immediate_serialized_repetition(self):
  old,scope=prior('search_ar_serialized');result=master.checker.StateResult('source-backed boundary','000000000','AR','Site Not Reachable','');result.success=False;result._cc_ar_rate_limited=True
  for lookup,expected in [(old,master.AR_TRANSIENT_RETRY_ATTEMPTS),(master.search_ar_serialized,1)]:
   with patch.object(master,'search_ar_name_variants_once',return_value=result)as search,patch.object(master,'ar_transient_unreachable_result',return_value=True),patch.object(master,'lab_sales_ar_access_block_is_terminal',return_value=False),patch.object(master,'AR_LAST_LOOKUP_FINISHED',0),patch.object(master,'AR_LOOKUP_MIN_INTERVAL_SECONDS',0),patch.object(master,'AR_TRANSIENT_RETRY_DELAY_SECONDS',0):
    scope.update({k:getattr(master,k)for k in ['search_ar_name_variants_once','ar_transient_unreachable_result','lab_sales_ar_access_block_is_terminal','AR_LAST_LOOKUP_FINISHED','AR_LOOKUP_MIN_INTERVAL_SECONDS','AR_TRANSIENT_RETRY_DELAY_SECONDS']});self.assertIs(lookup(MagicMock(),MagicMock()),result);self.assertEqual(search.call_count,expected)
 def test_rate_limited_fallback_does_not_restore_prior_negative(self):
  old,scope=prior('search_ar_name_variants_once');c=next(c for c in json.loads((ROOT/'receipts.json').read_bytes())if c['ein']=='742162248');org=master.checker.Organization(c['name'],c['ein']);query=parse_qs(urlsplit(c['query_url']).query)['name'][0]
  # Supplemental invocation boundaries; actual Hope Media refusal is in fixture.
  for lookup,fixed in [(old,False),(master.search_ar_name_variants_once,True)]:
   negative=master.checker.StateResult(org.organization_name,org.ein,'AR',master.checker.STATUS_NOT_REGISTERED,'');negative.success=True;limited=master.checker.StateResult(query,org.ein,'AR','Site Not Reachable','');limited.success=False;limited._cc_ar_rate_limited=True
   with patch.object(master,'search_ar_precise',side_effect=[negative,limited]),patch.object(master,'ar_high_signal_alias_retry_names',return_value=[query]):
    scope['search_ar_precise']=master.search_ar_precise;scope['ar_high_signal_alias_retry_names']=master.ar_high_signal_alias_retry_names;result=lookup(MagicMock(),org)
   self.assertEqual(result.status,'Site Not Reachable'if fixed else master.checker.STATUS_NOT_REGISTERED)
 def test_hidden_notice_and_usable_grid_are_not_rate_failures(self):
  notice='Limit Exceeded If you would like to obtain a larger set of corporation data, please see: Bulk Download.'
  for body in ['<html><script>'+notice+'</script></html>','Limit Exceeded only','Bulk Download only','Registration Date\n'+notice,'No Results Found\n'+notice]:self.assertFalse(master.ar_rate_limit_page(body))
if __name__=='__main__':unittest.main()
