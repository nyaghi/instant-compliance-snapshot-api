"""Original source regressions. Synthetic adverse controls count separately."""
import os,ast,hashlib,io,json,subprocess,time,types,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import registry_snapshot_server as m
from deployment import me_alias_review

ROOT=Path(__file__).resolve().parents[1]
F=ROOT/'testing/fixtures/me-sc-random30-20261224'

def old_function(name):
    source=subprocess.check_output(['git','show','11cd0f1:registry_snapshot_server.py'],cwd=ROOT,env={k:v for k,v in os.environ.items()if not k.startswith('GIT_CONFIG_')}).decode('utf8')
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name==name)
    namespace=dict(vars(m));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-source','exec'),namespace)
    return namespace[name]

class SourceRegressions(unittest.TestCase):
    def test_original_scanned_990_employer_header_recovers_without_a_text_layer(self):
        raw=(F/'sc-scanned-employer-first-page.pdf').read_bytes()
        self.assertEqual(old_function('form990_pdf_organization_ein')(raw,time.monotonic()+10),'')
        self.assertEqual(m.form990_pdf_organization_ein(raw,time.monotonic()+30),'540678752')

    def test_independently_captured_iona_scan_uses_employer_rather_than_preparer_ein(self):
        raw=(F/'sc-iona-original-scanned-990-page.pdf').read_bytes()
        self.assertEqual(old_function('form990_pdf_organization_ein')(raw,time.monotonic()+10),'')
        self.assertEqual(m.form990_pdf_organization_ein(raw,time.monotonic()+30),'133508093')

    def test_sparse_public_inspection_overlay_cannot_hide_a_foreign_employer_ein(self):
        raw=(F/'sc-affiliate-original-sparse-text-990-page.pdf').read_bytes()
        self.assertEqual(old_function('form990_pdf_organization_ein')(raw,time.monotonic()+10),'')
        self.assertEqual(m.form990_pdf_organization_ein(raw,time.monotonic()+30),'541382657')
        self.assertNotEqual(m.form990_pdf_organization_ein(raw,time.monotonic()+10),'540678752')

    def maine(self,lookup):
        request=json.loads((F/'original-reviewed-request.json').read_bytes())
        profile=json.loads((F/'me-requested-organization.json').read_bytes())
        row=json.loads((F/'me-indexed-source-row.json').read_bytes())
        raw=(F/'me-official-alias-detail.html').read_bytes()
        org=m.checker.Organization(request['organization_name'],request['ein'])
        class Opener:
            def open(self,*args,**kwargs):return io.BytesIO(raw)
        with patch.object(m,'public_profile_for_ein',return_value=profile),patch.object(m,'identity_source_result',side_effect=OSError('Recorded auxiliary corroboration unavailable')):
            row['address_evidence']=m.registry_address_evidence(org.ein,row['location'],registry_state='ME')
            token=m.REVIEWED_NAME_CONTEXT.set({org.ein:tuple(request['alternate_names'])})
            try:return lookup(org,row,Opener(),True,'')
            finally:m.REVIEWED_NAME_CONTEXT.reset(token)

    def test_source_indexed_alias_retains_its_actual_legal_heading_and_unknown_deadline(self):
        before=self.maine(old_function('me_result_from_search'))
        self.assertEqual(before.status,'Unable to Confirm');self.assertFalse(getattr(before,'_cc_identity_review',None))
        after=self.maine(m.me_result_from_search)
        row=after._cc_identity_review['records'][0]
        self.assertEqual(row['name'],"OPERATION BLESSING INT'L. RELIEF & DEVELOPMENT CORP")
        self.assertEqual(row['identifier'],'CO5310');self.assertEqual(row['status'],'Pending')
        self.assertEqual(row['expiration'],'');self.assertFalse(after.success)
        self.assertFalse(after._cc_identity_review['search_complete'])
        self.assertIn('license continues',after.source_note)

    def test_original_source_binding_rejects_another_credential_or_undocumented_alias(self):
        raw=(F/'me-official-alias-detail.html').read_text(encoding='utf8')
        self.assertTrue(me_alias_review.bound_legal_name(m,raw,"ORPHAN'S PROMISE",'CO5310'))
        self.assertEqual(me_alias_review.bound_legal_name(m,raw,"ORPHAN'S PROMISE",'CO9999'),'')
        self.assertEqual(me_alias_review.bound_legal_name(m,raw,'Another unrelated organization','CO5310'),'')

    def test_capture_view_does_not_change_the_signed_identity_or_filing_decision(self):
        result=self.maine(m.me_result_from_search)
        data={'state':'ME','ein':'540678752','status':'Needs Review','success':False,
              'reason_code':result.reason_code,'_worker_identity_review':result._cc_identity_review}
        preserved=json.loads(json.dumps(data));view=me_alias_review.visual_result(data)
        self.assertEqual(data,preserved);self.assertTrue(view['success'])
        self.assertEqual(view['matched_registry_identifier'],'CO5310')
        self.assertEqual(data['_worker_identity_review']['records'][0]['status'],'Pending')
        self.assertIs(me_alias_review.visual_result({**data,'state':'SC'}).get('_worker_identity_review'),data['_worker_identity_review'])

    def test_original_maine_index_article_order_does_not_create_a_new_identity_conflict(self):
        raw=(F/'me-article-index-detail.html').read_text(encoding='utf8')
        legal=me_alias_review.bound_legal_name(m,raw,'SARCOMA FOUNDATION OF AMERICA INC, THE','CO12154')
        self.assertEqual(legal,'THE SARCOMA FOUNDATION OF AMERICA INC')
        with patch.object(m,'public_profile_for_ein',side_effect=AssertionError('Equivalent source names need no new identity request')):
            self.assertFalse(me_alias_review.unconfirmed_legal_identity(m,m.checker.Organization('Sarcoma Foundation of America Inc.','522275294'),legal,'SARCOMA FOUNDATION OF AMERICA INC, THE'))

    def test_three_original_maine_application_error_searches_are_not_completed_negatives(self):
        for ein in ['731386920','272258044','132896345']:
            raw=(F/f'me-application-error-{ein}.html').read_text(encoding='utf8')
            with self.subTest(ein=ein),patch.object(m,'lab_me_application_recovery_enabled',return_value=False):
                self.assertIsNone(old_function('me_raise_public_application_error')(raw))
                with self.assertRaises(m.MainePublicApplicationError):m.me_raise_public_application_error(raw)
        self.assertIsNone(m.me_raise_public_application_error((F/'me-official-alias-detail.html').read_text(encoding='utf8')))

    def test_signed_maine_identity_decisions_never_invent_a_filing_status_or_negative(self):
        source=self.maine(m.me_result_from_search)
        context={**source._cc_identity_review,'owner':['local-qa@example.test','device']}
        data=dict(state='ME',ein='540678752',organization_name=source.organization_name,
                  status=source.status,success=False,comments=source.source_note,source_note=source.source_note)
        with patch.object(m,'trial_identity',return_value={'permanent_staging':True}),patch.object(m,'NY_CONNECTOR_SIGNING_KEY','local-test-only-key-'*4),patch.object(m,'log_event'),patch.object(m,'identity_fetch',side_effect=AssertionError('Signed decisions must use retained source evidence')):
            m.attach_identity_review(data,context)
            payload=dict(token=data['identity_review']['token'],candidate_id=data['identity_review']['candidates'][0]['id'],state='ME',ein=data['ein'])
            accepted=m.resolve_identity_review({**payload,'action':'accept'},'local-qa@example.test','device')
            self.assertEqual(accepted['status'],'Pending');self.assertTrue(accepted['success'])
            self.assertEqual(accepted['matched_registry_identifier'],'CO5310')
            self.assertFalse(accepted.get('computed_due_date'))
            rejected=m.resolve_identity_review({**payload,'action':'reject'},'local-qa@example.test','device')
            self.assertEqual(rejected['status'],'Unable to Confirm');self.assertFalse(rejected['success'])
            cleared=m.resolve_identity_review({**payload,'token':accepted['identity_review']['token'],'action':'clear'},'local-qa@example.test','device')
            self.assertFalse(cleared['identity_review']['candidates'][0]['decision'])
            with self.assertRaises(ValueError):m.resolve_identity_review({**payload,'action':'accept'},'other@example.test','device')
            # Render the real public signed-decision objects. Internal signed
            # interpretation fields are intentionally absent from the cards.
            program="global.window={};require('./web-staging/identity-review.js');let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>console.log(JSON.stringify(JSON.parse(s).map(window.CCIdentityReview.statusLabel))));"
            labels=json.loads(subprocess.check_output(['node','-e',program],cwd=ROOT,input=json.dumps([data,accepted,rejected,cleared]).encode()))
            self.assertEqual(labels,['Confirm match','Pending','Registry check incomplete','Confirm match'])

    def test_sc_retains_a_bound_unproven_identity_but_excludes_an_explicit_foreign_ein(self):
        # Supplemental transport/filing controls; the HTML is the original source.
        request=json.loads((F/'original-reviewed-request.json').read_bytes())
        form=(F/'sc-original-form.html').read_text(encoding='utf8')
        listing=(F/'sc-indexed-alias-result.html').read_text(encoding='utf8')
        detail=(F/'sc-original-legal-detail.html').read_text(encoding='utf8')
        for proof in ['', '999999999']:
            session=Mock();session.get.return_value.text=form
            def post(url,data,**kwargs):
                return Mock(text=detail if data.get('ctl00$MainContent$Hidden_CharityID')=='12402' else listing)
            session.post.side_effect=post
            token=m.REVIEWED_NAME_CONTEXT.set({request['ein']:tuple(request['alternate_names'])})
            try:
                with patch.object(m,'curl_requests',Mock(Session=Mock(return_value=session))), \
                     patch.object(m,'build_search_queries',return_value=["ORPHAN'S PROMISE"]), \
                     patch.object(m,'literal_name_retrieval_forms',return_value=["ORPHAN'S PROMISE"]), \
                     patch.object(m,'sc_detail_filing_ein',return_value=proof), \
                     patch.object(m,'trial_identity',return_value={'permanent_staging':True}):
                    result=m.sc_official_detail_lookup(m.checker.Organization(request['organization_name'],request['ein']))
                if proof:
                    self.assertFalse(result and getattr(result,'_cc_identity_review',None))
                    self.assertFalse(result and result.success and result.status not in ['Not registered','Not Registered'])
                else:
                    self.assertFalse(result.success)
                    rows=result._cc_identity_review['records']
                    self.assertEqual(len(rows),1);self.assertEqual(rows[0]['identifier'],'P12402')
                    self.assertEqual(rows[0]['name'],'Christian Broadcasting Network, Inc.')
                    self.assertEqual(rows[0]['_identity_outcome'],'possible')
            finally:m.REVIEWED_NAME_CONTEXT.reset(token)

    def test_third_original_unproven_record_reproduces_before_and_offers_a_signed_choice_after(self):
        folder=F/'sc-bsa-original-inputs';capture=json.loads((folder/'CAPTURE.json').read_bytes())
        for prior in [True,False]:
            used=set()
            class Session:
                def request(self,method,url,**kwargs):
                    records=[r for r in capture['actual_http_requests']if r['sequence']not in used and r['method']==method and r['url']==url and r.get('data')==kwargs.get('data')and r.get('params')==kwargs.get('params')]
                    if not records:raise AssertionError('Missing own original request: '+method+' '+url)
                    row=records[0];used.add(row['sequence']);raw=(folder/row['body']).read_bytes()
                    assert hashlib.sha256(raw).hexdigest()==row['sha256']
                    return types.SimpleNamespace(text=raw.decode('utf8','replace'),content=raw,url=row['response_url'],status_code=row['status'],headers={'Content-Type':row.get('content_type','')},raise_for_status=lambda:None)
                def get(self,url,**kwargs):return self.request('get',url,**kwargs)
                def post(self,url,**kwargs):return self.request('post',url,**kwargs)
            with patch.object(m,'curl_requests',Mock(Session=Mock(return_value=Session()))),patch.object(m,'APP_VERSION','2026.09.29.2-performance-lab'),patch.object(m,'trial_identity',return_value={'permanent_staging':True}),patch.object(m,'identity_fetch',side_effect=AssertionError('No unrecorded source')):
                lookup=old_function('sc_official_detail_lookup')if prior else m.sc_official_detail_lookup
                result=lookup(m.checker.Organization(capture['organization']['name'],capture['organization']['ein']))
                self.assertFalse(result.success)
                if prior:self.assertEqual(result.status,'Unable to Confirm');self.assertFalse(getattr(result,'_cc_identity_review',None))
                else:
                    row=result._cc_identity_review['records'][0]
                    self.assertEqual(row['identifier'],'P2000');self.assertEqual(row['raw_status'],'Terminated')
                    self.assertEqual(row['status'],'Closed / Withdrawn / Canceled')
                    self.assertEqual(row['_identity_outcome'],'possible')

if __name__=='__main__':unittest.main()
