"""Isolated Chromium capture of complete OR identity and an empty server report list."""
import copy,html,io,json,os,re,threading,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
import registry_snapshot_server as m
from deployment import source_visual_adapters as v,state_snapshots as ss,or_export_evidence as export

def body(org,index,*,empty=True):
    ein=re.sub(r'\D','',org['ein']);registration=str(70000+index);charity=str(80000+index)
    periods='' if empty else '<li class="reportperiod">Fiscal Year Beginning 10/1/2024 and Ending 9/30/2025</li>'
    return (f'<h1>OFFLINE MODELED FIXTURE — NOT STATE EVIDENCE</h1><div id="report"><div class="name">{html.escape(org["name"])}</div>'
        f'<table id="info"><tr><td>Status:</td><td>Registered</td></tr><tr><td>Registration:</td><td>#{registration}</td></tr>'
        f'<tr><td>Federal EIN:</td><td>{ein[:2]}-{ein[2:]}</td></tr></table>'
        f'<div id="reports"><h3>Reports</h3><div id="treport-{charity}"><ul>{periods}</ul></div></div>'
        '<div id="disclaimer"><h3>Disclaimer:</h3>Official source limitations</div></div>')

def capture(browser,pw,org,index,*,empty=True,mutate=None,after_image=False,raw_fixture=None,identifiers=None):
    ein=re.sub(r'\D','',org['ein']);reg=str(70000+index);charity=str(80000+index)
    if identifiers:charity,reg=identifiers
    url='https://justice.oregon.gov/Charities/Charity/details?charityID='+charity
    shown=body(org,index,empty=empty) if raw_fixture is None else raw_fixture
    if mutate:shown=mutate(shown)
    requests=[];wait_limits=[]
    class Borrowed:
        def close(self):pass
        def new_context(self,**kwargs):
            context=browser.new_context(**kwargs)
            def route(r):
                requests.append(r.request.url)
                if r.request.url==url:r.fulfill(status=200,content_type='text/html; charset=utf-8',body=shown)
                elif r.request.url=='https://justice.oregon.gov/Charities/Scripts/details.js':r.fulfill(status=200,content_type='text/javascript',body='')
                else:raise AssertionError('Unexpected live request '+r.request.url)
            context.route('**/*',route)
            original=context.new_page
            def page():
                p=original();wait=p.wait_for_function
                def wait_for_function(*args,**kw):
                    wait_limits.append(kw['timeout'])
                    return wait(*args,**{**kw,'timeout':min(kw['timeout'],250) if mutate else kw['timeout']})
                p.wait_for_function=wait_for_function
                if after_image:
                    shot=p.screenshot
                    def screenshot(**kw):
                        raw=shot(**kw);p.locator('#info').evaluate('(e)=>e.textContent="Changed source identity"');return raw
                    p.screenshot=screenshot
                return p
            context.new_page=page
            return ss.ContextCaptureProxy(context)
    class PW:
        def __enter__(self):return pw
        def __exit__(self,*args):pass
    row=[charity,reg,'','',ein,'',org['name'],'','','','','','','','10/1/2024','9/30/2025']
    master=SimpleNamespace(or_snapshot_row_for_ein=lambda x:row,
        BROWSER_LOOKUP_SEMAPHORE=threading.BoundedSemaphore(1),
        checker=SimpleNamespace(sync_playwright=lambda:PW()),launch_lookup_browser=lambda *a,**k:Borrowed())
    data=dict(state='OR',ein=ein,organization_name=org['name'],matched_registry_name=org['name'],
        matched_registry_identifier=ein[:2]+'-'+ein[2:],source_url='https://justice.oregon.gov/charities',
        status='Upcoming Filing',success=True,comments='Dated official download: latest fiscal year9/30/2025; next period9/30/2026 due2/15/2027.')
    original=copy.deepcopy(data);run=ss.CaptureRun(org['name'],ein,'OR');stop=time.monotonic()+40
    token=ss.CURRENT.set(run);deadline=ss.DEADLINE.set(stop)
    record=dict(CharityID=charity,Registration=reg,EIN=ein,Name=org['name'],FiscalPeriodEnd='9/30/2025')
    try:
        with patch.object(m,'or_snapshot_row_dict_for_ein',return_value=record):
            v.capture_selected_source(master,data,run,stop)
            finished=run.finish(data)
    finally:ss.CURRENT.reset(token);ss.DEADLINE.reset(deadline)
    assert data==original, 'Capture changed classification or identity'
    assert requests.count(url)==1 and len(requests)<=2,requests
    assert all(0<n<=30000 for n in wait_limits),wait_limits
    return finished,run

class EmptyReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.p=sync_playwright().start();cls.browser=cls.p.chromium.launch(headless=True)
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.p.stop()

    def test_reported_source_html_preserves_original_identity_and_labels_dated_extract(self):
        root=Path(os.environ['CC_THREE_OUTPUT'])
        raw=(root/'OR-DETAIL.html').read_text(encoding='utf-8-sig')
        # Keep every actual source field and its exact selected identifiers.
        org=dict(name='Association of Universities for Research in Astronomy Inc.',ein='860138043')
        finished,run=capture(self.browser,self.p,org,0,raw_fixture=raw,identifiers=('82230','71587'))
        self.assertEqual(finished['evidence_capture'],'captured')
        asset=finished['_worker_source_archives'][0]
        meta,original=ss.validate_asset(asset,ein=org['ein'],state='OR',run_id=run.run_id)
        self.assertTrue(meta['or_export_evidence']['portal_reports_empty'])
        self.assertEqual(meta['or_export_evidence']['portal_periods'],[])
        pdf=ss.render_pdf(meta,original);(root/'OR-EMPTY-REPORTS.pdf').write_bytes(pdf)
        pages=PdfReader(io.BytesIO(pdf));text='\n'.join(p.extract_text() for p in pages.pages)
        self.assertGreaterEqual(len(pages.pages),2)
        self.assertIn('No filing periods are displayed',text)
        self.assertIn('dated official download',text)
        self.assertIn('not a screenshot of the portal',re.sub(r'\s+',' ',text))
        self.assertEqual(finished['status'],'Upcoming Filing')

    def test_500_distinct_inputs_capture_empty_reports_without_extra_source_requests(self):
        roster=json.loads(Path(os.environ['CC_THREE_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({x['ein'] for x in roster}),500)
        for i,org in enumerate(roster):
            finished,run=capture(self.browser,self.p,org,i)
            self.assertEqual(finished['evidence_capture'],'captured',(org,finished['evidence_metrics']))
            self.assertTrue(run.or_portal_reports_empty)
            asset=finished['_worker_source_archives'][0]
            meta,raw=ss.validate_asset(asset,ein=org['ein'],state='OR',run_id=run.run_id)
            self.assertEqual(meta['or_export_evidence']['row']['EIN'],org['ein'])
            self.assertTrue(meta['or_export_evidence']['portal_reports_empty'])
            self.assertEqual(finished['status'],'Upcoming Filing')
            if (i+1)%50==0:print(f'{i+1}/500 OR isolated original-layout captures passed',flush=True)

    def test_fiscal_fields_remain_captured_and_adverse_identity_or_partial_shell_never_becomes_evidence(self):
        org=dict(name='Modeled public charity',ein='123456789')
        good,run=capture(self.browser,self.p,org,600,empty=False)
        self.assertEqual(good['evidence_capture'],'captured');self.assertFalse(run.or_portal_reports_empty)
        for mutate in [lambda s:s.replace('12-3456789','98-7654321'),lambda s:s.replace('#70600','#99999'),
            lambda s:s.replace(org['name'],'Other Organization'),lambda s:s.replace('treport-80600','treport-99999'),
            lambda s:s.replace('<ul></ul>','<ul><li>Loading</li></ul>'),lambda s:s.replace('id="disclaimer"','id="missing"'),
            lambda s:s+'<p>Verify you are human</p>']:
            bad,_=capture(self.browser,self.p,org,600,mutate=mutate)
            self.assertEqual(bad['evidence_capture'],'unavailable')
        bad,_=capture(self.browser,self.p,org,600,after_image=True)
        self.assertEqual(bad['evidence_capture'],'unavailable')
        value={'schema':1,'source_url':export.SOURCE,'row':dict(EIN='123456789',CharityID='80600'),
            'sha256':'a'*64,'downloaded_at':'2026-12-13','portal_periods':[['1/1/2025','12/31/2025']],'portal_reports_empty':True}
        with self.assertRaises(ValueError):export.validate(value,dict(state='OR',ein='123456789',source_url='https://justice.oregon.gov/Charities/Charity/details?charityID=80600'))

if __name__=='__main__':unittest.main()
