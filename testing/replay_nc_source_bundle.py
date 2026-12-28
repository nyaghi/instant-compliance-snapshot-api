"""Offline replay of unmodified, independently captured NC DOM and pixels.

Never creates source rows or substitutes organization fields. Missing captures
are reported; no response from another query may stand in for them.
"""
import argparse
import base64
from contextlib import ExitStack
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import urljoin, urlsplit, urldefrag
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import registry_snapshot_server as master
from deployment import state_snapshots as snapshots
from playwright.sync_api import sync_playwright


def stamp(value):return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()


def run(case_dir, *, worker_revision=None, model_fresh_session=False):
    case_dir=Path(case_dir).resolve()
    case=json.loads((case_dir/'CASE.json').read_text(encoding='utf-8'))
    alternate_names=case.get('reviewed_alternate_names',[])
    if alternate_names:
        provenance=json.loads((case_dir/case['reviewed_name_provenance']).read_text(encoding='utf-8'))
        original=Path(provenance['source_path'])
        if not original.is_absolute():original=case_dir/original
        if (provenance.get('reviewed_names')!=alternate_names
                or hashlib.sha256(original.read_bytes()).hexdigest()!=provenance['sha256']):
            raise ValueError('Reviewed alternate names require unchanged original identity evidence')
    captures=[]
    for path in sorted((case_dir/'fresh').glob('*.json')):
        data=json.loads(path.read_text(encoding='utf-8'))
        if not all(k in data for k in ['main_html','source_url','captured_at','public_text']):continue
        item={'path':path,'image':path.with_suffix('.png'),'data':data}
        item['embedded_scripts']=[urljoin(data['source_url'],tag['src'])
                                  for tag in BeautifulSoup(data['main_html'],'html.parser').find_all('script',src=True)]
        item['decorative_assets']=[urldefrag(urljoin(data['source_url'],tag.get('href') or tag.get('xlink:href')))[0]
                                  for tag in BeautifulSoup(data['main_html'],'html.parser').find_all('use')
                                  if tag.get('href') or tag.get('xlink:href')]
        if urlsplit(data['source_url']).path=='/online_services/search/Charities_Results':
            match=re.search(r'Words:\s+(Starting With|All Words|Exact)\s+Organization Name\s+(.+?)\s+Search\s*Time',data['public_text'],re.S)
            if not match:raise ValueError('Original query echo missing: '+str(path))
            item['search_name']=re.sub(r'\s+',' ',match[2]).strip()
            item['search_mode']={'Starting With':'STARTS_WITH','All Words':'ALL_WORDS','Exact':'EXACT_MATCH'}[match[1]]
            selected=BeautifulSoup(data['main_html'],'html.parser').select('.usa-pagination__button.usa-current')
            if len(selected)>1:raise ValueError('Multiple selected source pages')
            item['search_page']=int(selected[0].get_text(strip=True)) if selected else 1
        captures.append(item)
    # Retain every original, but explicitly use the latest capture per exact
    # query/URL when an independently recorded recheck is available.
    ordered=sorted(captures,key=lambda x:stamp(x['data']['captured_at']))
    searches={(x['search_mode'],x['search_name'].casefold(),x['search_page']):x for x in ordered if 'search_name' in x}
    def exact_search(query):
        # NC may normalize capitalization in its displayed query echo. The
        # native reader admits that exact case-insensitive comparison only.
        return searches.get((query.get('search_mode','STARTS_WITH'),query['name'].casefold(),1))
    profiles={x['data']['source_url']:x for x in ordered if '/charities_profile/' in x['data']['source_url']}
    histories={x['data']['source_url']:x for x in ordered if '/charities_filings/' in x['data']['source_url']}
    if not searches:raise ValueError('No original searches')
    source=(ROOT/'deployment/staging_connector/registry-content.js').read_text(encoding='utf-8')
    marker='  async function handle(m) {'
    if source.count(marker)!=1:raise ValueError('Collector exposure marker changed')
    source=source.replace(marker,'  globalThis.NCReplay={ncRows,ncProfile,ncFilings,handle};\n'+marker)
    # Manual captures can be hours apart. That acquisition interval is not
    # execution time and must not expire a signed offline continuation.
    attempts=[];blocked_assets=[];queries=[];missing=[];clock=[max(stamp(x['data']['captured_at']) for x in captures)]
    report={'organization_name':case['organization_name'],'ein':case['ein'],
            'reviewed_alternate_names':alternate_names,
            'identity_input_boundary':'Entered identity plus separately reviewed source-backed alternate names, where supplied; external alternate-name discovery is not replayed.',
            'mode':'offline replay of original NC DOM and original screenshots',
            'live_product_validation':False,'source_input_mutations':[],
            'source_files':[{'path':str(x['path']),'sha256':hashlib.sha256(x['path'].read_bytes()).hexdigest()}for x in captures],
            'queries':queries,'passed':False}
    if alternate_names:
        report['reviewed_name_provenance_sha256']=hashlib.sha256(
            (case_dir/case['reviewed_name_provenance']).read_bytes()).hexdigest()
        report['reviewed_name_source_sha256']=provenance['sha256']
    report['selected_captures']={**{'search:'+k[0]+':'+k[1]+':page'+str(k[2]):str(v['path']) for k,v in searches.items()},
                                **{k:str(v['path']) for k,v in profiles.items()}}
    report['replay_timing_note']='Clock fixed at the latest original observation. The local snapshot boundary executes on that virtual command clock; each unchanged original document/pixel acquisition time is retained separately. Collection intervals and frozen lookup_seconds are not product speed measurements.'
    report['snapshot_capture_boundary']='offline virtual command clock; historical original pixels, not a fresh live capture'
    report['original_snapshot_provenance']=[]
    report['candidate_runtime_sha256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
        for name in ['registry_snapshot_server.py','deployment/staging_connector/registry-content.js',
                     'web-staging/identity-review.js','deployment/nc_selected_history.py',
                     'deployment/nc_history_rebind.py','deployment/nc_rate_limit_recovery.py',
                     'deployment/staging_connector/registry-worker.js','deployment/staging_connector/protocol.js']}
    report['replay_contract_version']=4
    receipt=case_dir/'LOCAL-REPLAY.json'
    # An exception must invalidate the current receipt, never leave an older
    # green run available for the accounting gate.
    if receipt.exists():
        previous=receipt.read_bytes()
        (case_dir/('REPLAY-HISTORY-'+hashlib.sha256(previous).hexdigest()+'.json')).write_bytes(previous)
    receipt.write_text(json.dumps(report,indent=2),encoding='utf-8')
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw, ExitStack() as stack:
        browser=pw.chromium.launch(headless=True)
        stack.callback(browser.close)
        context=browser.new_context()
        current=[None]
        def route(request):
            item=current[0]
            if item is not None and request.request.url==urldefrag(item['data']['source_url'])[0]:
                request.fulfill(status=200,content_type='text/html',body='<meta charset="utf-8">'+item['data']['main_html'])
            elif request.request.resource_type=='script' and request.request.url in item['embedded_scripts']:
                blocked_assets.append(request.request.url);request.fulfill(status=200,content_type='text/javascript',body='')
            elif request.request.url in item['decorative_assets']:
                blocked_assets.append(request.request.url)
                request.fulfill(status=200,content_type='image/svg+xml',body='<svg xmlns="http://www.w3.org/2000/svg"/>')
            else:attempts.append(request.request.url);request.abort()
        context.route('**/*',route)
        page=context.new_page()
        local_page_errors=[]
        page.on('pageerror',lambda error:local_page_errors.append(str(error)))
        def collect(item, query, kind):
            current[0]=item;page.goto(item['data']['source_url'])
            original_pages={str(key[2]):value['data']['main_html'] for key,value in searches.items()
                if kind=='ncRows' and key[:2]==(query.get('search_mode','STARTS_WITH'),query['name'].casefold())}
            # UI navigation scaffolding uses only separately captured, original
            # pages of this exact source query. Record fields are never created
            # or edited, and another query cannot stand in for a missing page.
            page.evaluate('''pages=>{window.originalNCPages=pages;window.originalNCVisitedPages=[1];}''',original_pages)
            page.add_script_tag(content='''window.chrome={runtime:{id:'offline-original-source',onMessage:{addListener(){}}}};
                document.addEventListener('click',e=>{const a=e.target.closest('a[id^="Page_a_"]');
                  if(a){const n=a.id.slice(7);if(window.originalNCPages[n]){e.preventDefault();
                    document.body.innerHTML=window.originalNCPages[n];window.originalNCVisitedPages.push(Number(n));}return;}
                  const b=e.target.closest('button[aria-controls]');if(b){
                  const panel=document.getElementById(b.getAttribute('aria-controls'));b.setAttribute('aria-expanded','true');
                  if(panel){panel.hidden=false;panel.style.display='block';}}});''')
            page.add_script_tag(content=source)
            try:
                result=page.evaluate('''async({query,kind})=>{try{return await NCReplay[kind](query)}catch(error){
              if(!/^REGISTRY_NC_[A-Z_]+$/.test(error.message))throw error;
              return {ok:false,reason:'NY_CONNECTOR_'+error.message,
                ...(error.ncPartialCandidates?{nc_partial_candidates:error.ncPartialCandidates}:{})};}}
                  ''',{'query':query,'kind':kind})
            except Exception:
                (case_dir/'READER-FAILURE.json').write_text(json.dumps({'query':query,
                    'available_pages':list(original_pages),'page_errors':local_page_errors,
                    'unexpected_requests':attempts,'dom':page.evaluate('''()=>({
                      visited:window.originalNCVisitedPages,
                      current:[...document.querySelectorAll('.usa-current')].map(e=>e.innerText),
                      buttons:document.querySelectorAll('#resultsSection .usa-accordion__button').length,
                      expanded:document.querySelectorAll('#resultsSection [aria-expanded="true"]').length,
                      head:document.querySelector('main')?.innerText.slice(0,500)})''')},indent=2),encoding='utf-8')
                raise
            if kind=='ncRows':
                report.setdefault('original_pagination_replays',[]).append({'query':query,
                    'pages_visited':page.evaluate('window.originalNCVisitedPages'),
                    'source_pages_available':sorted(map(int,original_pages))})
            result['_qa_ready']=page.evaluate('''async()=>await NCReplay.handle({action:'registry-ready'})''')
            return result
        store=snapshots.SQLiteStore(Path(temp)/'originals.sqlite')
        stack.enter_context(patch.object(snapshots,'STORE',store))
        origin='https://fixture-final-four.onrender.com'
        stack.enter_context(patch.object(master,'trial_identity',return_value={'origin':origin,'permanent_staging':True}))
        stack.enter_context(patch.object(master,'is_verified_internal_passcode',return_value=True))
        stack.enter_context(patch.object(master,'NY_CONNECTOR_SIGNING_KEY','offline-local-test-key'*3))
        stack.enter_context(patch.object(master.time,'time',side_effect=lambda:clock[0]))
        stack.enter_context(patch.object(master,'log_event'))
        # Unknown independent identity evidence stays unknown. Do not invent a
        # same-EIN address or network response to force an automatic match.
        stack.enter_context(patch.object(socket,'create_connection',side_effect=AssertionError('No external network in offline replay')))
        identity_captures={}
        for path in (case_dir/'identity-fetch').glob('*.json'):
            saved=json.loads(path.read_text(encoding='utf-8'))
            body=(path.parent/saved['response_file']).read_bytes()
            if hashlib.sha256(body).hexdigest()!=saved['response_sha256']:
                raise ValueError('Original identity response changed: '+str(path))
            identity_captures[saved['source_url']]=(path,saved,body)
        report['identity_source_replays']=[]
        def original_identity_fetch(url, deadline, **kwargs):
            captured=identity_captures.get(url)
            if captured is None:
                (case_dir/'IDENTITY-FETCH-MISSING.json').write_text(json.dumps(
                    {'source_url':url,'note':'Required public identity response has not been independently captured; no response was invented.'},indent=2),encoding='utf-8')
                raise AssertionError('Missing original identity-source response; see IDENTITY-FETCH-MISSING.json')
            path,saved,body=captured
            report['identity_source_replays'].append({'source_url':url,'receipt':str(path),
                'response_sha256':saved['response_sha256']})
            return body
        stack.enter_context(patch.object(master,'identity_fetch',side_effect=original_identity_fetch))
        auth={'email':'local-qa@example.org','admin_passcode':'local-test-only','device_id':'offline-replay-device'}
        def request(payload):return master.final_four_connector_request(auth|payload,origin)
        # Match the staging frontend's advertised NC protocols. Omitting these
        # would skip the actual bounded original-capture and recovery paths.
        code,response=request({'action':'start','state':'NC','organization_name':case['organization_name'],'ein':case['ein'],
            'mode':'standard','alternate_names':alternate_names,
            'evidence_protocol':'nc-selected-history-v1',
            'nc_partial_originals_protocol':'nc-partial-originals-v1','recovery_protocol':'nc-fresh-search-v1'})
        report['source_failures']=[]
        worker_job=None
        modeled_recovery=False
        report['worker_replay']={'boundary':'Original source responses and pixels; navigation/form submission/Chrome ownership are local doubles.',
                                'revision':worker_revision or 'candidate','steps':[]}
        for _ in range(30):
            if response.get('phase')!='search':break
            q=response['query'];queries.append(dict(q))
            if (model_fresh_session and not modeled_recovery and q['operation']=='search'
                    and worker_job and worker_job.get('ncProfileEvidence')):
                # Supplemental fault injection into an otherwise unchanged real
                # source bundle. This is not an observed 429 or a live retry.
                code,response=request({'action':'fail','query_id':response['query_id'],
                    'check_token':response['check_token'],'reason':'NY_CONNECTOR_NC_RATE_LIMITED'})
                assert code==200 and response['recovery']['action']=='fresh_browser'
                report['supplemental_transport_fault_model']={'reason':'NY_CONNECTOR_NC_RATE_LIMITED',
                    'observed_source_failure':False,'additional_qualified_organizations':0}
                worker_job=None;modeled_recovery=True
                continue
            operation=q['operation'];snapshot=None;history_result=None
            if operation=='search':
                item=exact_search(q)
                if item is None:missing.append(q);break
                collected=collect(item,q,'ncRows')
            elif operation=='detail':
                item=profiles.get(q['url'])
                if item is None:missing.append(q);break
                collected=collect(item,q,'ncProfile')
                history=histories.get(q['url'].replace('/charities_profile/','/charities_filings/'))
                if history is not None and q.get('history')!='profile' and collected.get('ok'):
                    history_result=collect(history,q,'ncFilings');history_result.pop('_qa_ready',None)
                clock[0]=max(clock[0],stamp(item['data']['captured_at']))
                report['original_snapshot_provenance'].append({'query':q,'path':str(item['path']),
                    'original_acquired_at':item['data']['captured_at'],
                    'original_image_sha256':hashlib.sha256(item['image'].read_bytes()).hexdigest(),
                    'offline_capture_clock':clock[0]})
                snapshot={'query':q,'source_url':item['data']['source_url'],
                          'captured_at':clock[0],
                          'public_text':item['data']['public_text'],
                          'image':base64.b64encode(item['image'].read_bytes()).decode()}
            else:missing.append(q);break
            if operation=='search' and collected.get('evidence'):
                report.setdefault('source_response_counts',[]).append({'query':q,
                    'complete':collected['evidence'].get('complete'),
                    'returned_rows':collected['evidence'].get('total')})
            ready=collected.pop('_qa_ready',{})
            worker_input={'query':q,'source':collected,'history':history_result,'snapshot':snapshot,
                'profile_source_failure':('NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR'
                    if ready.get('source_failure')=='REGISTRY_NC_PROFILE_SOURCE_ERROR' else None),
                'job':worker_job,'command_id':response['query_id'],'now_ms':int(clock[0]*1000),
                'remaining_ms':response.get('lookup_remaining_ms',300000),'worker_revision':worker_revision}
            executed=subprocess.run(['node',str(ROOT/'testing/replay_nc_worker_step.cjs')],
                input=json.dumps(worker_input),capture_output=True,text=True,encoding='utf-8',check=True)
            worker=json.loads(executed.stdout);worker_job=worker['job']
            if worker_revision is None:
                assert worker['worker_source_sha256']==report['candidate_runtime_sha256']['deployment/staging_connector/registry-worker.js']
            report['worker_replay']['steps'].append({'query':q,'trace':worker['trace'],'error':worker.get('error'),
                                                   'worker_source_sha256':worker['worker_source_sha256']})
            collected=worker.get('result') or {'ok':False,'reason':worker.get('error') or 'NY_CONNECTOR_INCOMPLETE'}
            snapshot=worker.get('snapshot')
            payload={'action':'advance' if collected.get('ok') else 'fail',
                'query_id':response['query_id'],'check_token':response['check_token']}
            if collected.get('ok'):
                payload['evidence']=collected['evidence']
                if snapshot is not None:payload['state_snapshot']=snapshot
            else:
                payload.update({k:v for k,v in collected.items() if k in {'reason','nc_partial_candidates'}})
                report['source_failures'].append({'query':q,**collected})
            code,response=request(payload)
            if code!=200:raise ValueError('Signed request rejected: '+str(response))
        report.update(phase=response.get('phase'),missing_captures=missing,unexpected_network_requests=attempts,
                      omitted_embedded_script_assets=blocked_assets,
                      external_requests_sent=0)
        report['additional_original_source_replays']=[]
        used={(q.get('search_mode','STARTS_WITH'),q['name'].casefold())for q in queries if q.get('operation')=='search'}
        for key,item in searches.items():
            if key[2]!=1 or key[:2] in used:continue
            name=item['search_name'];q={'state':'NC','operation':'search','name':name}
            if key[0]!='STARTS_WITH':q['search_mode']=key[0]
            collected=collect(item,q,'ncRows')
            collected.pop('_qa_ready',None)
            if not collected.get('ok'):
                report['additional_original_source_replays'].append({'query':name,'reader_result':collected})
                continue
            original=collected['evidence']
            parsed=master.final_four_search_evidence(original,'NC',q)
            report['additional_original_source_replays'].append({'query':name,
                'source_cards':original['total'],'parsed_rows':len(parsed),
                'source_conditions':sorted({(row.get('License','')[:2] or 'numberless')+' | '
                    +row.get('CSL Type','')+' | '+row.get('Status','')for row in original['rows']})})
        if missing:
            report['result']='Original capture required for this exact query'
        elif response.get('phase')!='complete':
            report['result']=response
        else:
            result=response['result'];report['first_result']=result
            review=result.get('identity_review',{})
            if review.get('candidates'):
                expected=case['source_expected']['matching_record']
                chosen=next((r for r in review['candidates'] if r['identifier']==expected),None)
                if chosen is None:raise AssertionError('Expected source record is missing from review')
                page.goto('about:blank')
                page.set_content('<h1>Local CharityClarity QA: original source replay</h1><div id="review"></div>')
                page.add_script_tag(content=(ROOT/'web-staging/identity-review.js').read_text(encoding='utf-8'))
                page.evaluate('''result=>{window.localDecision=[];CCIdentityReview.render(document.querySelector('#review'),result,
                  async(id,action)=>window.localDecision.push({id,action}),async()=>{});}''',result)
                await_count=page.get_by_role('button',name='Accept match',exact=True).count()
                confirm_count=page.get_by_role('button',name='Confirm this record',exact=True).count()
                assert await_count+confirm_count<=3
                controls=page.get_by_role('button',name='Confirm this record' if review.get('exclusive') else 'Accept match',exact=True)
                index=next(i for i,candidate in enumerate(review['candidates'][:3]) if candidate['id']==chosen['id'])
                controls.nth(index).click()
                assert page.evaluate('window.localDecision')==[{'id':chosen['id'],'action':'accept'}]
                page.screenshot(path=str(case_dir/'LOCAL-REVIEW-UI.png'),full_page=True)
                report['native_match_control_exercised']=True
                # Local signed-decision exercise; never a real user decision.
                for candidate in review['candidates']:
                    result=master.resolve_identity_review({'token':result['identity_review']['token'],
                        'state':'NC','ein':result['ein'],'candidate_id':candidate['id'],
                        'action':'accept' if candidate['id']==chosen['id'] else 'reject'},auth['email'],auth['device_id'])
                report['signed_confirmation']='local accept/reject exercise on original source records'
            else:report['signed_confirmation']='not applicable: no identity choice in this scenario'
            report['final_result']=result
            expected=case['source_expected']
            checked={key:result.get(key)for key in ['state','status','success','matched_registry_identifier',
                'matched_registry_name','raw_status_text','computed_due_date','renewal_date','evidence_url']}
            observed=case_dir/'FIRST-COMPLETED-REPLAY.json'
            def safe(value):
                if isinstance(value,dict):return {k:safe(v)for k,v in value.items()if k not in {'token','check_token','admin_passcode'}}
                if isinstance(value,list):return [safe(v)for v in value]
                return value
            if not observed.exists():
                # Preserve the first completed result, including a failure.
                observed.write_text(json.dumps(safe(report),indent=2,default=str),encoding='utf-8')
            receipt.write_text(json.dumps(safe(report),indent=2,default=str),encoding='utf-8')
            assert result['matched_registry_identifier']==expected['matching_record'],checked
            assert result['raw_status_text']==expected['raw_status'],checked
            assert result['status']==expected['interpreted_status'],checked
            if (review.get('search_complete') is False
                    and result['status'] not in {'Unable to Confirm','Needs Review'}):
                assert 'not all north carolina results could be verified' in result['comments'].lower(),result['comments']
                assert 'This status uses the record you confirmed.' in result['comments'],result['comments']
                assert 'result count is inconsistent' not in result['comments'],result['comments']
                report['incomplete_confirmation_warning_checked']=True
            due=expected.get('controlling_due',expected.get('extension'))
            if due in (None,''):
                assert result.get('computed_due_date') in (None,''),checked
            else:assert result.get('computed_due_date')==due,checked
            assert result.get('renewal_date')==expected['latest_renewal'],checked
            for key,value in expected.get('result_fields',{}).items():
                assert result.get(key)==value,(key,result.get(key),value)
            ref=result.get('evidence_url','')
            if expected.get('negative'):
                assert result['status']=='Not Registered' and result['success'] is True
                assert not ref and not result.get('confirmation_required')
                assert result.get('search_history_url','').endswith('/search-history.pdf')
                assert not report['source_failures']
                assert not any(q['operation']=='detail'for q in queries)
                for q in queries:
                    observed=collect(exact_search(q),q,'ncRows')
                    assert observed['ok'] and observed['evidence']['complete'] is True
                    rows=observed['evidence']['rows']
                    if rows:
                        # A completed negative can contain wrong entities.
                        # Require the manually reviewed, exact source identities;
                        # never equate arbitrary nonzero results with a negative.
                        excluded=expected.get('excluded_source_records',{})
                        identities={r['License']:r['CSL Legal Name'] for r in rows}
                        assert identities==excluded,(identities,excluded)
                    else:assert observed['evidence']['total']==0
                report['evidence_limitation']='Product saves a search account, without a state snapshot, for this negative. Original search DOM and pixels are preserved separately in this QA bundle.'
            else:
                assert ref.startswith('/state-snapshots/'),checked
                ident=ref.rsplit('/',1)[-1][:-4]
                meta,pdf=snapshots.saved_pdf(ident,store)
                assert meta['identifier']==expected['matching_record']
                assert meta['source_url']==expected['source_url']
                (case_dir/'replayed-original-profile.pdf').write_bytes(pdf)
                report['evidence_pdf_sha256']=hashlib.sha256(pdf).hexdigest()
            # Exercise the actual evidence renderer used beneath comments,
            # separately from the links inside candidate-choice cards.
            page.goto('about:blank')
            page.set_content('<h2>Comments</h2><section id="comments"></section>')
            page.add_script_tag(content=(ROOT/'web-staging/identity-review.js').read_text(encoding='utf-8'))
            page.evaluate('''result=>{const box=document.querySelector('#comments');
              box.appendChild(document.createTextNode(result.comments||''));
              CCIdentityReview.renderEvidence(box,result);}''',result)
            label='View Names Searched (PDF)' if expected.get('negative') else 'View State Snapshot (PDF)'
            # Identity acceptance can leave a denied application inconclusive.
            # The UI explicitly labels that original as identity accepted; keep
            # checking the exact candidate name and the original PDF URL.
            if review.get('candidates') and result['status'] in {'Unable to Confirm', 'Needs Review'}:
                label='View State Snapshot (PDF) — '+chosen['name']+' (identity accepted)'
            link=page.locator('#comments').get_by_role('link',name=label,exact=True)
            assert link.count()==1,'Expected evidence link is absent beneath comments'
            expected_ref=result['search_history_url'] if expected.get('negative') else ref
            assert link.get_attribute('href')==page.evaluate("ref=>'/evidence-preview.html?document='+encodeURIComponent(ref)",expected_ref)
            page.screenshot(path=str(case_dir/'LOCAL-COMMENTS-UI.png'),full_page=True)
            report['comments_evidence_link_checked']=True
            assert not attempts,attempts
            report['passed']=True
    # Tokens and local mock authentication never belong in public QA receipts.
    def redact(value):
        if isinstance(value,dict):return {k:redact(v) for k,v in value.items() if k not in {'token','check_token','admin_passcode'}}
        if isinstance(value,list):return [redact(v)for v in value]
        return value
    report=redact(report)
    (case_dir/'LOCAL-REPLAY.json').write_text(json.dumps(report,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'passed':report['passed'],'phase':report.get('phase'),'missing_captures':missing,
                      'queries':queries,'source_inputs_mutated':False},indent=2))
    return report['passed']


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('case_dir');args=parser.parse_args()
    raise SystemExit(0 if run(args.case_dir)else 1)
