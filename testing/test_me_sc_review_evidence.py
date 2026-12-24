"""Original ME/SC images through archive, signed decisions and local UI rendering.

Three state/organization cases, plus separately identified synthetic controls.
These tests do not constitute the 100-organization state gate.
"""
import base64,copy,hashlib,json,os,socket,tempfile,time,types,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
import registry_snapshot_server as m
from deployment import state_snapshots as ss,sc_review_evidence
from deployment.staging_workflows import public_result

ROOT=Path(__file__).resolve().parents[1]
F=ROOT/'testing/fixtures/me-sc-random30-20261224'
OWNER=['local-source-qa@example.test','local-source-device']


class OriginalReviewEvidence(unittest.TestCase):
    def test_original_images_survive_archive_accept_reject_and_undo(self):
        rendered=[]
        with tempfile.TemporaryDirectory()as directory,patch.object(m,'trial_identity',return_value={'permanent_staging':True}),patch.object(m,'NY_CONNECTOR_SIGNING_KEY','local-source-test-key-'*4),patch.object(m,'APP_VERSION','local-source-staging'),patch.object(m,'log_event'),patch.object(socket.socket,'connect',side_effect=AssertionError('Offline original-source test')):
            store=ss.SQLiteStore(str(Path(directory)/'evidence.sqlite'))
            token=ss.STORE_OVERRIDE.set(store)
            try:
                for state,ein in [('SC','540678752'),('SC','133563114'),('ME','540678752')]:
                    with self.subTest(state=state,ein=ein):
                        worker=json.loads((F/f'{state.lower()}-{ein}-worker-result.json').read_bytes())
                        source=worker['_worker_source_archives'][0]
                        raw=(F/source.pop('original_image')).read_bytes();source['content']=base64.b64encode(raw).decode()
                        worker['_worker_identity_review']['owner']=OWNER
                        persisted=ss.persist_worker_result(None,worker,{'state':state,'payload':{'ein':ein}},store=store)
                        with patch.dict(os.environ,{'CE_STAGING_WORKFLOW_VERSION':worker['app_version'],'CE_FINAL_FOUR_CHILD':'0'}):
                            data=public_result(m,{'phase':'done','state':state,'result':persisted},{'ein':ein,'name':worker['organization_name'],'mode':'standard','states':[state]})
                        card=data['identity_review']['candidates'][0]
                        self.assertTrue(card['evidence_url'].startswith('/state-snapshots/'))
                        metadata,pdf=ss.saved_pdf(card['evidence_url'].rsplit('/',1)[1].split('.')[0],store)
                        self.assertEqual(metadata['identifier'],card['identifier'])
                        self.assertEqual(metadata['source_sha256'],hashlib.sha256(raw).hexdigest())
                        self.assertTrue(pdf.startswith(b'%PDF'))
                        common=dict(token=data['identity_review']['token'],candidate_id=card['id'],state=state,ein=ein)
                        accepted=m.resolve_identity_review({**common,'action':'accept'},*OWNER)
                        self.assertEqual(accepted['status'],worker['_worker_identity_review']['records'][0]['status'])
                        self.assertEqual(accepted['evidence_url'],card['evidence_url'])
                        self.assertEqual(accepted['matched_registry_identifier'],card['identifier'])
                        if state=='ME':
                            self.assertEqual(accepted['status'],'Unable to Confirm')
                            self.assertFalse(accepted['success']);self.assertFalse(accepted.get('computed_due_date'))
                        rejected=m.resolve_identity_review({**common,'action':'reject'},*OWNER)
                        self.assertEqual(rejected['status'],'Not Registered'if data['identity_review']['search_complete']else'Unable to Confirm')
                        self.assertFalse(rejected['evidence_url'])
                        undone=m.resolve_identity_review({**common,'token':accepted['identity_review']['token'],'action':'clear'},*OWNER)
                        self.assertFalse(undone['identity_review']['candidates'][0]['decision'])
                        self.assertEqual(undone['identity_review']['candidates'][0]['evidence_url'],card['evidence_url'])
                        rendered.append(dict(original=data,accepted=accepted,rejected=rejected,undone=undone))
            finally:ss.STORE_OVERRIDE.reset(token)
        # Local UI only: no source query and no real user decision. Render the
        # exact public objects, rather than inserting absent internal fields.
        from playwright.sync_api import sync_playwright
        with sync_playwright()as playwright:
            options={'headless':True}
            installed_chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
            if installed_chrome.exists():options['executable_path']=str(installed_chrome)
            browser=playwright.chromium.launch(**options)
            try:
                page=browser.new_page();page.route('**/*',lambda route:route.abort())
                page.set_content('<p>Local source replay interface test</p><main id="comments"></main><section id="choices"></section>')
                page.add_script_tag(content=(ROOT/'web-staging/identity-review.js').read_text(encoding='utf8'))
                observed=page.evaluate('''rows=>rows.map(row=>Object.fromEntries(Object.entries(row).map(([kind,result])=>{
                    const comments=document.querySelector('#comments'),choices=document.querySelector('#choices');
                    comments.replaceChildren();choices.replaceChildren();
                    CCIdentityReview.renderEvidence(comments,result);CCIdentityReview.render(choices,result,async()=>{},async()=>{});
                    return [kind,{label:CCIdentityReview.statusLabel(result),commentLinks:[...comments.querySelectorAll('a')].map(a=>a.getAttribute('href')),
                      buttons:[...choices.querySelectorAll('button')].map(b=>b.textContent)}];})))''',rendered)
                for original,view in zip(rendered,observed):
                    self.assertEqual(view['original']['label'],'Confirm match')
                    documents=[parse_qs(urlsplit(url).query).get('document',[url])[0]for url in view['accepted']['commentLinks']]
                    self.assertIn(original['accepted']['evidence_url'],documents)
                    self.assertTrue(any('Accept' in b or 'Confirm' in b for b in view['original']['buttons']))
                    self.assertTrue(any('Reject' in b for b in view['original']['buttons']))
                    self.assertEqual(view['undone']['label'],'Confirm match')
            finally:browser.close()

    def test_synthetic_multiple_choices_share_one_existing_visual_allowance(self):
        # Supplemental generated rows only; none count toward source coverage.
        rows=[dict(name='Controlled candidate '+str(i),identifier='P'+str(i),ein='',url='https://search.scsos.com/charities',status='Current',_identity_outcome='possible',match={'score':i})for i in range(1,6)]
        result=dict(state='SC',ein='123456789',reason_code='SC_SCOPE_CANDIDATE_REVIEW',_worker_identity_review=dict(records=rows))
        preserved=copy.deepcopy(result);run=types.SimpleNamespace(state='SC',ein='123456789')
        with patch('deployment.source_visual_adapters.capture_selected_sc_source')as capture:
            self.assertTrue(sc_review_evidence.capture(m,result,run,time.monotonic()+60))
            self.assertEqual([call.args[1]['matched_registry_identifier']for call in capture.call_args_list],['P5','P4','P3'])
            self.assertEqual(len({call.args[3]for call in capture.call_args_list}),1)
        self.assertEqual(result,preserved)
        rows[4]['ein']='999999999'
        with patch('deployment.source_visual_adapters.capture_selected_sc_source')as capture:
            sc_review_evidence.capture(m,result,run,time.monotonic()+60)
            self.assertNotIn('P5',[call.args[1]['matched_registry_identifier']for call in capture.call_args_list])
        with patch('deployment.source_visual_adapters.capture_selected_sc_source')as capture:
            self.assertFalse(sc_review_evidence.capture(m,{**result,'reason_code':'SHORT_ALIAS_IDENTITY_REVIEW'},run,time.monotonic()+60))
            capture.assert_not_called()


if __name__=='__main__':unittest.main()
