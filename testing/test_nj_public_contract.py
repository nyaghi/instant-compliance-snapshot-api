"""Source-backed public portal migration regression; synthetic guards separate."""
import ast,copy,hashlib,json,subprocess,unittest
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import registry_snapshot_server as m
from deployment.nj_public_contract import view_from_page,configuration_schema,grid_attributes,detail_record_id
from deployment.completed_response_history import nj_rows

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/nj-public-contract-20261226'
BASE='https://charportal.dca.njoag.gov'
NEW_VIEW='Portal - Charity Public - Public Search Subgrid'
def read(name):return (FIX/name).read_text(encoding='utf8')
def data(name):return json.loads(read(name))

@lru_cache(maxsize=1)
def baseline():
    source=subprocess.check_output(['git','show','60bd8dea4e8e99b7e921cbc85a965ea681740867:registry_snapshot_server.py'],cwd=ROOT).decode('utf8')
    scope=dict(vars(m))
    functions=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)
               and (n.name.startswith('nj_') or n.name.startswith('search_nj_'))]
    exec(compile(ast.Module(body=functions,type_ignores=[]),'<preserved-ABV-NJ>', 'exec'),scope)
    return SimpleNamespace(**scope)

class Response:
    def __init__(self,url,body,status=200,kind='json'):
        self.url=url;self.status_code=self.status=status;self.headers={'Content-Type':'application/'+kind}
        self.raw=body.encode('utf8');self.closed=False
    def iter_content(self):return iter([self.raw])
    def json(self):return json.loads(self.raw)
    def close(self):self.closed=True

class CapturedSession:
    def __init__(self,test):self.test=test;self.calls=[]
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def request(self,method,url,**kwargs):
        self.calls.append((method,url))
        self.test.assertTrue(kwargs['verify']);self.test.assertTrue(kwargs['stream'])
        self.test.assertFalse(kwargs['allow_redirects'])
        self.test.assertLessEqual(kwargs['timeout'],4)
        if '/GetListViewConfiguration/' in url:
            if 'Charity%20Public%20-' not in url:return Response(url,read('old-view-error.json'),500)
            cfg=data('configuration.json')
            # Session-only transport placeholders; no organization data changed.
            cfg['layouts'][0]['Base64SecureConfiguration']='fixture-session-configuration'
            return Response(url,json.dumps(cfg))
        if '/_layout/tokenhtml' in url:return Response(url,'<input name="__RequestVerificationToken" value="fixture-session-token">',kind='html')
        if '/_services/entity-grid-data.json/' in url:
            p=kwargs['json'];self.test.assertEqual(p['search'],'362171729')
            self.test.assertEqual(p['page'],1)
            self.test.assertFalse(any(p.get(k)for k in ['filter','metaFilter','odataFilterQuery','nlSearchFilter']))
            return Response(url,read('easter-seals-grid.json'))
        if '/CHR-Public-Details-Page/' in url:
            self.test.assertIn('id=f6a7fafc-9ea8-e411-80d1-005056903f20',url)
            self.test.assertNotIn('rid=',url)
            return Response(url,read('easter-seals-detail.html'),kind='html')
        if '/Charity-Registration/CHR-Public-Search-Page/' in url:return Response(url,read('public-search-fragment.html'),kind='html')
        raise AssertionError('Unexpected source route: '+url)

class PublicContract(unittest.TestCase):
    def setUp(self):
        self.org=m.checker.Organization('Easter Seals Inc.','362171729')
        self.body=read('easter-seals-detail.html')
        self.grid=data('easter-seals-grid.json')
    def test_baseline_files_match_provenance_manifest(self):
        for f in data('manifest.json')['files']:
            self.assertEqual(hashlib.sha256((FIX/f['file']).read_bytes()).hexdigest(),f['sha256'])
    def test_original_public_page_selects_current_entity_and_columns(self):
        view=view_from_page(read('public-search-fragment.html'))
        self.assertEqual(view,NEW_VIEW)
        self.assertEqual(configuration_schema(data('configuration.json'),view)['entity'],'crsm_charitypublic')
    def test_prior_build_fails_and_candidate_finishes_same_captured_transport(self):
        for fn,expected in [(baseline().search_nj_public_details,False),(m.search_nj_public_details,True)]:
            session=CapturedSession(self)
            with patch.object(m.curl_requests,'Session',return_value=session),patch.object(m,'nj_public_query_enabled',return_value=True), \
                 patch.object(m,'CAPTURE_EVIDENCE_SCREENSHOTS',False),patch.object(m,'CAPTURE_LIGHTWEIGHT_SOURCE_SNAPSHOT',False), \
                 patch.dict(baseline().search_nj_public_details.__globals__,{'nj_public_query_enabled':lambda:True}):
                result=fn(self.org)
            self.assertEqual(result is not None,expected)
            if expected:
                self.assertEqual(result[0].status,'Current')
                self.assertEqual(result[0].verified_registry_ein,'362171729')
                self.assertEqual(result[0].matched_registry_name,'EASTER SEALS INC')
                self.assertFalse(any('/retrieveRegistration/'in url for _,url in session.calls))
    def test_actual_grid_is_bound_to_exact_ein_and_is_not_mutated(self):
        original=copy.deepcopy(self.grid)
        request=SimpleNamespace(url=BASE+'/ _services/entity-grid-data.json/x',method='POST')
        request.url=BASE+'/_services/entity-grid-data.json/17c28f49-a0d6-41fa-9885-66e87d9c0e64'
        request.post_data_json={'search':'362171729','page':1,'filter':None,'metaFilter':'','odataFilterQuery':'','nlSearchFilter':''}
        response=SimpleNamespace(url=request.url,status=200,headers={'content-type':'application/json'},json=lambda:self.grid)
        request.response=lambda:response
        self.assertIsNone(baseline().nj_completed_query_rows(request,'362171729'))
        rows=m.nj_completed_query_rows(request,'362171729')
        self.assertEqual(rows[0][:2],('EASTER SEALS INC','CH0475600'))
        self.assertEqual(original,self.grid)
        self.assertIsNone(m.nj_completed_query_rows(request,'123456789'))
    def test_current_native_detail_has_authoritative_selected_status(self):
        self.assertIsNone(baseline().nj_selected_detail_fields(self.body))
        fields=m.nj_selected_detail_fields(self.body)
        self.assertEqual(fields['crsm_filestanding'],'Compliant')
        self.assertEqual(fields['accountnumber'],'CH0475600')
        result=m.checker.StateResult(self.org.organization_name,self.org.ein,'NJ','Unknown',BASE)
        result=m.nj_result_from_body(None,self.org,result,self.body,self.org.ein)
        self.assertEqual(result.status,'Current')
        self.assertNotIn('Noncompliant',result.raw_status_text)
    def test_original_public_entity_id_binds_selected_navigation(self):
        expected=self.grid['Records'][0]['Id']
        self.assertEqual(detail_record_id(self.body),expected)
        self.assertIsNone(detail_record_id(self.body.replace('</html>',
            '<input id="extra_EntityID" value="11111111-1111-1111-1111-111111111111"></html>')))
    def test_supplemental_conflict_input_keeps_signed_confirmation_on_new_native_path(self):
        # Original source record is unchanged. The one-digit input error is a
        # synthetic guard scenario and is not an independently evidenced org.
        from deployment.state_snapshots import CaptureRun
        fields=m.nj_selected_detail_fields(self.body)
        input_ein=fields['crsm_federalein'][:-1]+('8' if fields['crsm_federalein'][-1]!='8' else '7')
        org=m.checker.Organization(fields['name'],input_ein)
        url=BASE+'/CHR-Public-Details-Page/?id='+self.grid['Records'][0]['Id']+'&t=1798310215382'
        page=SimpleNamespace(frames=[SimpleNamespace(url=url,content=lambda:self.body)])
        with CaptureRun(org.organization_name,input_ein,'NJ') as run:
            self.assertEqual(m.nj_loaded_detail_body(page,org),self.body)
            hint=run.source_detail_hints[fields['accountnumber']]
            self.assertEqual(hint['public_record_id'],self.grid['Records'][0]['Id'])
            self.assertEqual(hint['source_schema'],'crsm_charitypublic')
        row={'name':fields['name'],'ein':fields['crsm_federalein'],'identifier':fields['accountnumber'],
             'url':url,'raw_status':fields['crsm_filestanding'],'status':'Current','nj_ein_conflict':True,'_identity_outcome':'conflict'}
        self.assertTrue(m.nj_conflict_review_allowed(row,org.organization_name,input_ein))
        self.assertFalse(m.nj_conflict_review_allowed({**row,'url':url+'&id=11111111-1111-1111-1111-111111111111'},org.organization_name,input_ein))
        base={'state':'NJ','ein':input_ein,'organization_name':org.organization_name,'status':'Needs Review','success':False,'comments':'Identity conflict.','source_url':url}
        with patch.object(m,'trial_identity',return_value={'origin':'local'}),patch.object(m,'NY_CONNECTOR_SIGNING_KEY','synthetic-unit-test-key-only-'*3):
            m.attach_identity_review(base,{'records':[row],'search_complete':False,'freshness':''})
            view=base['identity_review'];candidate=view['candidates'][0]
            request={'token':view['token'],'state':'NJ','ein':input_ein,'candidate_id':candidate['id']}
            accepted=m.resolve_identity_review({**request,'action':'accept'},'fixture@example.com','fixture-device')
            self.assertEqual(accepted['status'],'Current')
            rejected=m.resolve_identity_review({**request,'action':'reject'},'fixture@example.com','fixture-device')
            self.assertNotEqual(rejected['status'],'Not Registered')
    def test_public_summary_does_not_claim_historical_financial_statement_is_latest(self):
        self.assertEqual(m.nj_filing_context_from_body(self.body),{})
        result=m.checker.StateResult(self.org.organization_name,self.org.ein,'NJ','Unknown',BASE)
        result=m.nj_result_from_body(None,self.org,result,self.body,self.org.ein)
        self.assertEqual(result.source_confidence,'raw_status_without_filing_period_evidence')
        self.assertIn('12/31/2011',result.source_note)
        self.assertIn('does not identify that statement as the latest accepted filing',result.source_note)
        self.assertFalse(getattr(result,'computed_due_date',''))
    def test_completed_response_archive_reads_same_original_field_values(self):
        rows=nj_rows(self.grid)
        self.assertEqual(rows[0]['Name'],'EASTER SEALS INC')
        self.assertEqual(rows[0]['Registration Number'],'CH0475600')
    def test_synthetic_mixed_duplicate_unknown_and_wrong_entity_guards(self):
        record=copy.deepcopy(self.grid['Records'][0])
        for change in ['mixed','duplicate','entity']:
            value=copy.deepcopy(record)
            if change=='mixed':value['Attributes'].append({'Name':'name','DisplayValue':'EASTER SEALS INC'})
            if change=='duplicate':value['Attributes'].append(copy.deepcopy(value['Attributes'][0]))
            if change=='entity':value['EntityName']='unrecognized_entity'
            self.assertIsNone(grid_attributes(value))
        self.assertIsNone(view_from_page('<html><pages-grid list-id="Unknown View"></pages-grid></html>'))
    def test_synthetic_duplicate_or_mixed_detail_cannot_establish_selected_identity(self):
        for extra in ['<input id="crsm_registrationnumber" value="CH0475600" readonly>',
                      '<input id="accountnumber" value="CH0475600" readonly>']:
            self.assertIsNone(m.nj_selected_detail_fields(self.body.replace('</html>',extra+'</html>')))
    def test_synthetic_unsupported_selected_value_never_uses_unselected_options(self):
        import re
        for value in ['Denied','Unsupported source value']:
            with self.subTest(selected=value):
                changed=re.sub(r'(<option\b[^>]*selected[^>]*>).*?(</option>)',lambda hit:hit[1]+value+hit[2],self.body,flags=re.I|re.S)
                self.assertNotEqual(changed,self.body)
                self.assertIsNone(m.nj_selected_detail_fields(changed))
                result=m.checker.StateResult(self.org.organization_name,self.org.ein,'NJ','Unknown',BASE)
                result=m.nj_result_from_body(None,self.org,result,changed,self.org.ein)
                self.assertFalse(result.success)
                self.assertEqual(result.status,'Unable to Confirm')
                self.assertEqual(result.reason_code,'NJ_PUBLIC_SUMMARY_UNCONFIRMED')
    def test_no_non_nj_backend_function_changed_from_exact_prior_build(self):
        old=ast.parse(subprocess.check_output(['git','show','60bd8dea4e8e99b7e921cbc85a965ea681740867:registry_snapshot_server.py'],cwd=ROOT).decode('utf8'))
        new=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        a={n.name:ast.dump(n)for n in old.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        b={n.name:ast.dump(n)for n in new.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        self.assertEqual(set(a),set(b))
        changed={name for name in a if a[name]!=b[name]}
        self.assertTrue(changed)
        self.assertTrue(changed.issubset({'nj_selected_detail_fields','nj_loaded_detail_body','nj_selected_public_detail',
            'nj_filing_context_from_body','nj_exact_ein_exempt_row','nj_completed_query_rows','nj_name_exemption_result',
            'nj_complete_other_ein_rows','nj_complete_grid_excludes_org','search_nj_public_details','nj_result_from_body','nj_conflict_review_allowed'}),changed)

if __name__=='__main__':unittest.main()
