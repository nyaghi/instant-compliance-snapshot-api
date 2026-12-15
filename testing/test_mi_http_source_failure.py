"""MI's real HTTP failures remain source failures, never parser/identity decisions."""
import ast,json,os,socket,subprocess,time,traceback,types,unittest
from datetime import date,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from html import escape
import curl_cffi.requests as requests
import registry_snapshot_server as c
from deployment.source_availability import apply,classify

ROOT=Path(__file__).resolve().parents[1]
NEW=c.search_mi_http_completion_probe
BASE='6e67124'
ENTRY='https://www.ag.state.mi.us/CharitableTrust/frmDisclaimer.aspx'
SEARCH='https://www.ag.state.mi.us/CharitableTrust/frmDefault.aspx'

def probe(case,outcomes,fn=NEW,phase='entry',response_url=None):
    sessions=[];calls=[];unexpected=[]
    def forbid_network(*args,**kwargs):
        unexpected.append(''.join(traceback.format_stack(limit=7)))
        raise AssertionError('No live network during local source-failure validation')
    def factory(**kw):
        session=Mock();index=len(sessions);sessions.append(session)
        outcome=outcomes[min(index,len(outcomes)-1)]
        def request(method,url,**kw):
            calls.append((method,url))
            actual_phase='entry' if method=='GET' else 'accept' if 'frmDisclaimer' in url else 'ein'
            if actual_phase==phase and isinstance(outcome,int):
                response=SimpleNamespace(status_code=outcome,url=response_url or url)
                raise requests.exceptions.HTTPError(f'HTTP Error {outcome}: ',0,response)
            if actual_phase==phase and isinstance(outcome,Exception):raise outcome
            text=outcome if actual_phase=='ein' and isinstance(outcome,str) else '<html>Official form</html>'
            return SimpleNamespace(text=text,url=url,status_code=200,headers={},history=[],raise_for_status=lambda:None)
        session.get.side_effect=lambda url,**kw:request('GET',url,**kw)
        session.post.side_effect=lambda url,**kw:request('POST',url,**kw)
        return session
    org=c.checker.Organization(case['name'],case['ein'])
    with patch.object(c,'curl_requests',SimpleNamespace(Session=factory,exceptions=requests.exceptions)),\
         patch.object(c.time,'sleep'),patch.object(c,'mi_http_names_enabled',return_value=False),\
         patch.object(c,'trial_identity',return_value={'permanent_staging':True}),\
         patch.object(c,'enrich_registration_date_sources',return_value=None),\
         patch.object(c,'public_profile_for_ein',return_value={}),\
         patch.object(c,'identity_fetch',side_effect=forbid_network),\
         patch.object(socket.socket,'connect',side_effect=forbid_network):
        result=fn(org)
        data=c.response_data_for_lookup(result,'',org,case['name'],case['ein'],'MI',time.perf_counter())
        final=apply(data)
    if unexpected:raise AssertionError('Local model attempted an unmodeled network operation: '+unexpected[0])
    for session in sessions:session.close.assert_called_once()
    return result,final,calls

def positive(case):
    expiry=(date.today()+timedelta(days=365)).strftime('%m/%d/%Y')
    return f'1 record(s) found<br>12345<br>{escape(case["name"])}<br>{expiry}'

class MichiganHttpSourceFailure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show',BASE+':registry_snapshot_server.py'],cwd=ROOT).decode('utf-8')
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='search_mi_http_completion_probe')
        scope=dict(c.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'YM-MI-probe','exec'),scope)
        old=scope['search_mi_http_completion_probe']
        fn=types.FunctionType(old.__code__,c.__dict__,old.__name__,old.__defaults__)
        fn.__kwdefaults__=dict(retry_empty_ein=None);cls.old=staticmethod(fn)
        cls.case={'name':'Tread Lightly, Inc.','ein':'870481456'}

    def test_observed_500_preserved_through_actual_response_normalization(self):
        before,old,_=probe(self.case,[500],self.old)
        result,after,calls=probe(self.case,[500])
        self.assertEqual(old['status'],'Unable to Verify')
        self.assertEqual(after['status'],'Site Not Reachable')
        self.assertEqual(result.reason_code,'MI_SOURCE_HTTP_500')
        self.assertEqual(after['source_availability']['signal'],'MI_SOURCE_HTTP_500')
        self.assertIn('HTTP 500',after['comments']);self.assertFalse(after['success'])
        self.assertEqual(calls,[('GET',ENTRY),('GET',ENTRY)])
        self.assertEqual(len(result.source_attempts),len(before.source_attempts))

    def test_every_official_form_phase_and_supported_status_is_bounded(self):
        for phase in ['entry','accept','ein']:
            for code in [403,404,408,429,500,502,503,504,599]:
                with self.subTest(phase=phase,code=code):
                    result,data,calls=probe(self.case,[code],phase=phase)
                    self.assertEqual(data['status'],'Site Not Reachable')
                    self.assertFalse(data['success']);self.assertEqual(result.reason_code,f'MI_SOURCE_HTTP_{code}')
                    self.assertEqual(data['source_availability']['kind'],'rate_limited' if code==429 else 'source_error')
                    self.assertEqual(len(calls),2*(['entry','accept','ein'].index(phase)+1))

    def test_parser_text_foreign_origin_and_unrelated_http_codes_remain_uncertainty(self):
        for value,url in [(ValueError('HTTP 500 in parser'),'ignored'),(500,'https://other.example/frmDefault.aspx'),
                          (500,'https://www.ag.state.mi.us/unrelated'),(500,'http://www.ag.state.mi.us/CharitableTrust/frmDefault.aspx'),
                          (400,None),(422,None)]:
            result,data,_=probe(self.case,[value],response_url=url)
            self.assertEqual(result.reason_code,'STATE_RESPONSE_UNREADABLE')
            self.assertEqual(data['status'],'Unable to Verify');self.assertNotIn('source_availability',data)
        _,data,_=probe(self.case,['<html>Uninterpretable response</html>'])
        self.assertEqual(data['status'],'Unable to Verify');self.assertFalse(data['success'])

    def test_recovery_and_latest_failure_never_keep_an_outdated_http_classification(self):
        for text in ['No records found',positive(self.case)]:
            old,olddata,oldcalls=probe(self.case,[500,text],self.old)
            new,data,calls=probe(self.case,[500,text])
            self.assertEqual((new.success,new.status,new.matched_registry_identifier),
                             (old.success,old.status,old.matched_registry_identifier))
            self.assertEqual(calls,oldcalls);self.assertTrue(data['success'])
            self.assertNotIn('source_availability',data)
        result,data,_=probe(self.case,[500,ValueError('Malformed form')])
        self.assertEqual(result.reason_code,'STATE_RESPONSE_UNREADABLE');self.assertEqual(data['status'],'Unable to Verify')

    def test_classification_cannot_cross_state_or_override_positive_identity(self):
        for change in [{'state':'NC'},{'success':True},{'identity_review':{'candidates':[{'name':'Example'}]}},
                       {'matched_registry_identifier':'12345','confirmation_required':True}]:
            data=dict(state='MI',status='Unable to Verify',success=False,reason_code='MI_SOURCE_HTTP_500')|change
            self.assertIsNone(classify(data))

    def test_only_mi_probe_and_availability_classification_changed(self):
        for filename,names in [('registry_snapshot_server.py',['search_mi_http_completion_probe']),
                               ('deployment/source_availability.py',['classify','apply'])]:
            before=ast.parse(subprocess.check_output(['git','show',BASE+':'+filename],cwd=ROOT).decode('utf-8'))
            after=ast.parse((ROOT/filename).read_text(encoding='utf-8'))
            for name in names:
                old=next(n for n in before.body if getattr(n,'name','')==name)
                new=next(n for n in after.body if getattr(n,'name','')==name)
                after.body[after.body.index(new)]=old
            self.assertEqual(ast.dump(before),ast.dump(after))

    @unittest.skipUnless(os.getenv('CC_MI_ROSTER500'),'Recorded 500-organization roster required')
    def test_500_distinct_recorded_organizations(self):
        roster=json.loads(Path(os.environ['CC_MI_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({x['ein'] for x in roster}),500);proof=[]
        for case in roster:
            with self.subTest(ein=case['ein']):
                _,denied,_=probe(case,[500]);_,limited,_=probe(case,[429])
                self.assertEqual(denied['status'],'Site Not Reachable');self.assertFalse(denied['success'])
                self.assertEqual(limited['source_availability']['kind'],'rate_limited')
                paired=[]
                for text in ['No records found',positive(case)]:
                    old,olddata,oldcalls=probe(case,[text],self.old)
                    new,newdata,calls=probe(case,[text])
                    self.assertEqual((new.status,new.success,new.matched_registry_identifier),
                                     (old.status,old.success,old.matched_registry_identifier))
                    self.assertEqual(calls,oldcalls);self.assertTrue(newdata['success'])
                    paired.append(newdata['status'])
                recovered,data,_=probe(case,[500,positive(case)])
                self.assertTrue(data['success']);self.assertNotIn('source_availability',data)
                _,partial,_=probe(case,['<html>Uninterpretable response</html>'])
                self.assertFalse(partial['success']);self.assertEqual(partial['status'],'Unable to Verify')
                proof.append(dict(ein=case['ein'],name=case['name'],http500=denied['status'],http429=limited['status'],
                    healthy_negative=paired[0],healthy_positive=paired[1],recovered=data['status'],malformed_withheld=True))
        if os.getenv('CC_MI_PROOF500'):
            Path(os.environ['CC_MI_PROOF500']).write_text(json.dumps(dict(passed=True,state='MI',distinct_organizations=500,
                controlled_probe_and_normalization_cases=4000,live_searches=0,rows=proof),indent=2))

if __name__=='__main__':unittest.main()
