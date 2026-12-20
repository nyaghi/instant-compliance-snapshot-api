"""Staging connector contract, isolation, and unchanged master NY interpretation."""
import copy, json, os, subprocess, sys, threading, time, unittest, urllib.request, urllib.error
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registry_snapshot_server as c

ROW = {'orgName': 'Example National Foundation', 'ein': '123456789', 'orgID': '10-20-30'}
DETAIL = {**ROW, 'regType': 'NFP', 'regStatute': '7A', 'documents': {
    'Annual Filing for Charitable Organizations': [{'fiscalYearEnd': '12/31/2025'}]}}
class Clock(date):
    @classmethod
    def today(cls): return cls(2026, 9, 11)

class ConnectorTests(unittest.TestCase):
    def setUp(self):
        key=patch.object(c,'NY_CONNECTOR_SIGNING_KEY','test-only-signing-key-not-a-real-secret-20260911');key.start();self.addCleanup(key.stop)
        self.auth = {'email': 'connector-test@compliance-express.com', 'admin_passcode': c.ADMIN_PASSCODE, 'device_id': 'test-browser-session-a'}
        for target, value in [('date', Clock), ('public_profile_for_ein', Mock(return_value={}))]:
            p=patch.object(c,target,value);p.start();self.addCleanup(p.stop)
        p=patch.object(c,'build_search_queries',return_value=['Example National Foundation','Example National']);p.start();self.addCleanup(p.stop)
        self.session=Mock();self.session.__enter__=Mock(return_value=self.session);self.session.__exit__=Mock(return_value=False)
        p=patch.object(c.curl_requests,'Session',return_value=self.session);p.start();self.addCleanup(p.stop)
        response=Mock(status_code=200);response.json.return_value={'success':True,'statusCode':200,'data':copy.deepcopy(DETAIL)}
        self.session.get.return_value=response
    def request(self, **fields): return c.ny_connector_request({**self.auth,**fields},c.NY_CONNECTOR_ORIGIN)
    def start(self):
        code, state=self.request(action='start',organization_name=ROW['orgName'],ein=ROW['ein'])
        self.assertEqual(code,200);self.assertEqual(state['phase'],'search');return state
    def submit(self,state,rows=...,**override):
        evidence={'query':state['query'],'http_status':200,'success':True,'statusCode':200,'rows':[ROW] if rows is ... else rows}
        return self.request(action='advance',check_token=state['check_token'],query_id=state['query_id'],evidence={**evidence,**override})
    def test_ein_first_no_search_http_request_before_browser_response(self):
        self.assertEqual(self.start()['query'],{'ein':ROW['ein']});self.session.get.assert_not_called()
    def test_positive_details_are_fetched_from_state_and_existing_rules_apply(self):
        state=self.start();code,result=self.submit(state)
        self.assertEqual(code,200);self.assertEqual(result['phase'],'complete')
        self.assertEqual(result['result']['status'],'Current');self.assertEqual(result['result']['computed_due_date'],'11/15/2027')
        self.session.get.assert_called_once()
        self.assertEqual(self.session.get.call_args.args[0],c.NY_REGISTRY_API+'/RegistryDetail')
        self.assertEqual(self.session.get.call_args.kwargs['params'],{'orgID':ROW['orgID']})
    def test_no_record_only_after_all_master_queries_complete(self):
        state=self.start();queries=[]
        for _ in range(3):
            queries.append(state['query']);_,state=self.submit(state,[])
        self.assertEqual(queries,[{'ein':ROW['ein']},{'orgName':ROW['orgName']},{'orgName':'Example National'}])
        self.assertEqual(state['result']['status'],'Not Registered');self.session.get.assert_not_called()
    def test_name_match_after_completed_empty_ein(self):
        state=self.start();_,state=self.submit(state,[]);self.assertEqual(state['query'],{'orgName':ROW['orgName']})
        _,result=self.submit(state);self.assertEqual(result['result']['status'],'Current')
    def test_ambiguous_exact_eins_do_not_choose_first(self):
        _,result=self.submit(self.start(),[ROW,{**ROW,'orgID':'11-22-33'}])
        self.assertEqual(result['result']['status'],'Unable to Confirm')
        self.assertEqual(self.session.get.call_count,2)
        self.assertTrue(all(call.args[0].endswith('/RegistryDetail') for call in self.session.get.call_args_list))
    def test_wrong_first_row_does_not_win(self):
        _,result=self.submit(self.start(),[{**ROW,'ein':'987654321','orgName':'Other Corporation','orgID':'11-22-33'},ROW])
        self.assertEqual(result['result']['status'],'Current')
        self.assertEqual(self.session.get.call_args.kwargs['params'],{'orgID':'10-20-30'})
    def test_unrelated_malformed_ein_row_does_not_abort_complete_negative_search(self):
        state=self.start()
        for _ in range(3):
            _,state=self.submit(state,[{**ROW,'ein':'legacy format','orgName':'Unrelated Community Trust'}])
        self.assertEqual(state['result']['status'],'Not Registered')
        self.assertEqual(state['result']['status_reason'],'NY_COMPLETED_SEARCH_NO_MATCH')
        self.session.get.assert_not_called()
    def test_unrelated_malformed_ein_row_does_not_hide_valid_match(self):
        other={**ROW,'ein':'legacy format','orgName':'Unrelated Community Trust','orgID':'11-22-33'}
        _,result=self.submit(self.start(),[other,ROW])
        self.assertEqual(result['result']['status'],'Current')
        self.assertEqual(self.session.get.call_args.kwargs['params'],{'orgID':ROW['orgID']})
    def test_possible_malformed_ein_identity_remains_inconclusive(self):
        cases=[{**ROW,'ein':'legacy format'},
               {**ROW,'ein':'EIN 12-3456789','orgName':'Unrelated Community Trust'}]
        for row in cases:
            _,result=self.submit(self.start(),[row])
            self.assertEqual(result['result']['status'],'Unable to Confirm')
            self.assertNotEqual(result['result']['status_reason'],'NY_COMPLETED_SEARCH_NO_MATCH')
        self.session.get.assert_not_called()
    def test_malformed_ein_cannot_supply_a_discovered_name(self):
        code, state = self.request(action='start', purpose='identity',
                                   organization_name=ROW['orgName'], ein=ROW['ein'])
        self.assertEqual(code, 200)
        possible = {**ROW, 'ein': 'EIN 12-3456789', 'orgName': 'Unrelated Community Trust'}
        _, result = self.submit(state, [possible])
        identity = result['result']['identity']
        self.assertFalse(identity['complete'])
        self.assertEqual(identity['names'], [])

        _, state = self.request(action='start', purpose='identity',
                                organization_name=ROW['orgName'], ein=ROW['ein'])
        unrelated = {**ROW, 'ein': 'legacy format',
                     'orgName': 'Unrelated Community Trust', 'orgID': '11-22-33'}
        _, result = self.submit(state, [unrelated, ROW])
        identity = result['result']['identity']
        self.assertTrue(identity['complete'])
        self.assertEqual(len(identity['names']), 1)
    def test_wrong_live_detail_ein_or_id_is_inconclusive(self):
        for field,value in [('ein','987654321'),('orgID','11-22-33')]:
            self.session.get.return_value.json.return_value={'success':True,'statusCode':200,'data':{**DETAIL,field:value}}
            _,result=self.submit(self.start());self.assertEqual(result['result']['status'],'Unable to Confirm')
    def test_exemption_preserved(self):
        self.session.get.return_value.json.return_value={'success':True,'statusCode':200,'data':{**DETAIL,'regStatute':'EXEMPT'}}
        _,result=self.submit(self.start());self.assertEqual(result['result']['status'],'Exempt')
    def test_missing_filing_data_is_inconclusive(self):
        self.session.get.return_value.json.return_value={'success':True,'statusCode':200,'data':{**DETAIL,'documents':None}}
        _,result=self.submit(self.start());self.assertEqual(result['result']['status'],'Unable to Confirm')
    def test_verification_timeout_closed_browser_and_missing_connector_never_negative(self):
        for reason in ['NY_CONNECTOR_SEARCH_HTTP_ERROR','NY_CONNECTOR_SEARCH_UNSUCCESSFUL','NY_CONNECTOR_SEARCH_ROWS_INVALID','NY_CONNECTOR_SEARCH_IDENTITY_INVALID','NY_CONNECTOR_SEARCH_EIN_MISSING','NY_CONNECTOR_SEARCH_EIN_NULL','NY_CONNECTOR_SEARCH_EIN_TYPE','NY_CONNECTOR_SEARCH_EIN_FORMAT','NY_CONNECTOR_SEARCH_VERIFICATION_REJECTED','NY_CONNECTOR_VERIFICATION_REJECTED','NY_CONNECTOR_VERIFICATION_REQUIRED','NY_CONNECTOR_TIMEOUT','NY_CONNECTOR_BROWSER_CLOSED','NY_CONNECTOR_UNAVAILABLE','NY_CONNECTOR_BUSY','NY_CONNECTOR_VERIFICATION_NETWORK_ERROR','NY_CONNECTOR_SEARCH_NETWORK_ERROR','NY_CONNECTOR_UPDATE_REQUIRED']:
            state=self.start();_,result=self.request(action='fail',check_token=state['check_token'],reason=reason)
            self.assertEqual(result['result']['status'],'Unable to Confirm');self.assertFalse(result['result']['success']);self.assertEqual(result['result']['status_reason'],reason)
    def test_incomplete_malformed_wrong_query_extra_filters_are_inconclusive(self):
        cases=[{'http_status':401},{'success':False},{'statusCode':500},{'rows':None},
               {'rows':[{'orgName':'Missing identity'}]}, {'rows':[{**ROW,'orgID':'https://example.com'}]},
               {'query':{'ein':'987654321'}},{'query':{'ein':ROW['ein'],'state':'NY'}}, {'rows':[{**ROW,'token':'not-public-evidence'}]}]
        for fields in cases:
            _,result=self.submit(self.start(),**fields)
            self.assertEqual(result['result']['status'],'Unable to Confirm')
    def test_malformed_failure_reason_and_action_are_safe(self):
        for reason in [{}, [], None, 42]:
            state=self.start();code,result=self.request(action='fail',check_token=state['check_token'],reason=reason)
            self.assertEqual(code,200);self.assertEqual(result['result']['status'],'Unable to Confirm')
            self.assertEqual(result['result']['status_reason'],'NY_CONNECTOR_INCOMPLETE')
        for action in [{}, [], None, 42]:
            self.assertEqual(self.request(action=action)[0],400)
    def test_tokens_bound_to_device_and_email(self):
        state=self.start()
        for fields in [{'device_id':'another-browser-session'},{'email':'another@compliance-express.com'}]:
            code,_=self.request(action='advance',check_token=state['check_token'],query_id=state['query_id'],**fields);self.assertEqual(code,410)
    def test_recovery_failures_remain_inconclusive_without_changing_state_rules(self):
        for reason in ['NY_CONNECTOR_INTERRUPTED','NY_CONNECTOR_RECOVERY_PAGE_OPEN','NY_CONNECTOR_RECOVERY_COOLDOWN','NY_CONNECTOR_RECOVERY_FAILED','NY_CONNECTOR_RECOVERY_REJECTED']:
            state=self.start();code,result=self.request(action='fail',check_token=state['check_token'],reason=reason)
            self.assertEqual(code,200);self.assertEqual(result['result']['status'],'Unable to Confirm')
            self.assertFalse(result['result']['success']);self.assertEqual(result['result']['status_reason'],reason)
            self.assertTrue(result['result']['comments']);self.session.get.assert_not_called()
    def test_connector_version_is_bound_to_the_signed_check(self):
        shipped_version=json.loads((Path(__file__).resolve().parents[1]/'browser-connector/manifest.json').read_text())['version']
        for version in ['0.2.1','0.3.0','0.3.1','0.3.2','0.3.3','0.3.4','0.3.5',shipped_version]:
            code,state=self.request(action='start',organization_name=ROW['orgName'],ein=ROW['ein'],connector_version=version)
            self.assertEqual(code,200)
            _,result=self.submit(state)
            if version in {'0.4.1','0.4.2','0.5.0','0.5.1','0.5.2','0.5.3','0.5.4','0.5.5','0.5.6','0.5.7','0.5.8','0.5.9','0.5.10'}:
                self.assertEqual(result['query'], {'orgID': ROW['orgID']})
                _,result=self.submit(result,detail=DETAIL)
            self.assertEqual(result['result']['connector_version'],version)
            self.assertEqual(result['result']['status'],'Current')
        for invalid in [{},[],None,'99.0.0',42]:
            self.assertEqual(self.request(action='start',organization_name=ROW['orgName'],ein=ROW['ein'],connector_version=invalid)[0],400)
    def test_query_nonce_blocks_replays_and_cross_check_responses(self):
        a=self.start();b=self.start()
        code,_=self.request(action='advance',check_token=a['check_token'],query_id=b['query_id']);self.assertEqual(code,409)
        _,next_state=self.submit(a,[])
        code,_=self.request(action='advance',check_token=next_state['check_token'],query_id=a['query_id']);self.assertEqual(code,409)
        self.assertNotEqual(a['query_id'],next_state['query_id'])
    def test_short_lived_retry_refetches_live_detail_and_cannot_extend_expiry(self):
        state=self.start();self.submit(state);code,result=self.submit(state)
        self.assertEqual(code,200);self.assertEqual(result['result']['status'],'Current');self.assertEqual(self.session.get.call_count,2)
        with patch.object(c.time,'time',return_value=time.time()+301):self.assertEqual(self.submit(state)[0],410)
    def test_expired_and_tampered_tokens_fail_closed(self):
        state=self.start()
        with patch.object(c.time,'time',return_value=time.time()+301):self.assertEqual(self.submit(state)[0],410)
        original=state['check_token']
        for token in ['x'+original[1:],original[:-1]+('a' if original[-1]!='a' else 'b'),'malformed',original+'.extra']:
            self.assertEqual(self.submit({**state,'check_token':token})[0],410)
        self.assertEqual(self.request(action='cancel',check_token=original)[1]['phase'],'canceled')
    def test_staging_origin_internal_auth_and_valid_identity_required(self):
        for origin in ['','https://compliance-express.com','https://staging.compliance-express.com.evil.example']:
            self.assertEqual(c.ny_connector_request(self.auth,origin)[0],404)
        with patch.object(c,'APP_VERSION','2026.09.11.1'):
            self.assertEqual(self.request(action='start')[0],404)
        self.assertEqual(self.request(action='start',admin_passcode='invalid')[0],403)
        for ein in ['000000000','123','1234567890']:
            self.assertEqual(self.request(action='start',organization_name='Example',ein=ein)[0],400)
    def test_production_uses_same_ein_rules_with_origin_and_auth_isolation(self):
        production = 'https://www.compliance-express.com'
        with patch.object(c, 'APP_VERSION', '2026.09.22.1'):
            payload = {**self.auth, 'action': 'start', 'organization_name': ROW['orgName'], 'ein': ROW['ein'], 'connector_version': '0.4.0'}
            code, state = c.ny_connector_request(payload, production)
            self.assertEqual(code, 200); self.assertEqual(state['query'], {'ein': ROW['ein']})
            continuation = {**self.auth, 'action': 'advance', 'check_token': state['check_token'], 'query_id': state['query_id'],
                'evidence': {'query': state['query'], 'http_status': 200, 'success': True, 'statusCode': 200, 'rows': [ROW]}}
            code, result = c.ny_connector_request(continuation, production)
            self.assertEqual(code, 200); self.assertEqual(result['result']['status'], 'Current')
            self.assertEqual(c.ny_connector_request(continuation, 'https://compliance-express.com')[0], 410)
            self.assertEqual(c.ny_connector_request(continuation, c.NY_CONNECTOR_ORIGIN)[0], 404)
            for origin in ['', 'https://www.compliance-express.com.evil.example', 'http://www.compliance-express.com']:
                self.assertEqual(c.ny_connector_request(payload, origin)[0], 404)
            self.assertEqual(c.ny_connector_request({**payload, 'admin_passcode': 'wrong'}, production)[0], 403)
    def test_missing_or_different_signing_key_fails_closed(self):
        state=self.start()
        with patch.object(c,'NY_CONNECTOR_SIGNING_KEY',''):
            self.assertEqual(self.request(action='start')[0],503)
        with patch.object(c,'NY_CONNECTOR_SIGNING_KEY','a-different-test-only-key-12345678901234567890'):
            self.assertEqual(self.submit(state)[0],410)
    def test_continuation_works_across_fresh_processes_without_shared_memory(self):
        child='''import json,sys;from unittest.mock import patch;import registry_snapshot_server as c
p=json.load(sys.stdin);p.update(email='process-test@compliance-express.com',admin_passcode=c.ADMIN_PASSCODE,device_id='cross-process-browser')
with patch.object(c,'public_profile_for_ein',return_value={}),patch.object(c,'build_search_queries',return_value=['Example National Foundation']):
 print(json.dumps(c.ny_connector_request(p,c.NY_CONNECTOR_ORIGIN)))
'''
        def process(payload):
            env={**os.environ,'CE_NY_CONNECTOR_SIGNING_KEY':c.NY_CONNECTOR_SIGNING_KEY}
            result=subprocess.run([sys.executable,'-X','utf8','-c',child],input=json.dumps(payload),capture_output=True,text=True,encoding='utf-8',env=env,cwd=Path(__file__).resolve().parents[1],timeout=20)
            self.assertEqual(result.returncode,0,result.stderr);return json.loads(result.stdout)
        code,state=process({'action':'start','organization_name':ROW['orgName'],'ein':ROW['ein']});self.assertEqual(code,200)
        code,next_state=process({'action':'advance','check_token':state['check_token'],'query_id':state['query_id'],'evidence':{'query':state['query'],'http_status':200,'success':True,'statusCode':200,'rows':[]}})
        self.assertEqual(code,200);self.assertEqual(next_state['query'],{'orgName':ROW['orgName']})
        code,final=process({'action':'fail','check_token':next_state['check_token'],'reason':'NY_CONNECTOR_UNAVAILABLE'})
        self.assertEqual(code,200);self.assertEqual(final['result']['status'],'Unable to Confirm')
    def test_current_trial_connector_version_is_accepted_by_all_mature_states(self):
        origin = 'https://charityclarity-final-four-29-2.onrender.com'
        payload = {**self.auth, 'action': 'start',
                   'organization_name': ROW['orgName'], 'ein': ROW['ein']}
        with patch.object(c, 'trial_identity', return_value={'origin': origin}), \
                patch.dict(os.environ, {'CE_FINAL_FOUR_TRIAL': '1'}):
            shipped = json.loads((Path(__file__).resolve().parents[1] /
                                  'deployment/staging_connector/manifest.json').read_text(encoding='utf-8'))['version']
            for version in ('0.6.96', '0.6.97', '0.6.98', '0.6.100', '0.6.101', '0.6.102', '0.6.125', shipped):
                for state in ('NY', 'IL', 'GA'):
                    with self.subTest(version=version, state=state):
                        code, result = c.ny_connector_request(
                            {**payload, 'state': state, 'connector_version': version}, origin)
                        self.assertEqual(code, 200, result)
                        self.assertNotEqual(result.get('phase'), 'complete')
            code, _ = c.ny_connector_request({**payload, 'state': 'NY',
                                              'connector_version': '0.6.99'}, origin)
            self.assertEqual(code, 400)

    def test_real_http_handler_contract(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),c.RegistrySnapshotHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        request=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/ny-connector',data=json.dumps({**self.auth,'action':'start','organization_name':ROW['orgName'],'ein':ROW['ein']}).encode(),headers={'Content-Type':'application/json','Origin':c.NY_CONNECTOR_ORIGIN})
        with urllib.request.urlopen(request,timeout=3) as r:
            self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertEqual(json.load(r)['query'],{'ein':ROW['ein']})

if __name__=='__main__':unittest.main(verbosity=2)
