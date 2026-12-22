"""Offline MS replay of provenance-bound native HTTP responses and original DOM/pixels.

Never generates source rows, substitutes identities, or fills missing captures.
No credential or original browser session is used. Nothing is sent externally.
"""
import argparse,base64,hashlib,io,json,re,socket,sqlite3,subprocess,sys,tempfile,time
from contextlib import ExitStack,closing
from datetime import datetime,date
from pathlib import Path
from urllib.parse import urlsplit,urldefrag
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import registry_snapshot_server as master
from deployment import state_snapshots as snapshots

URL='https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def safe(x):
 if isinstance(x,dict):return {k:safe(v) for k,v in x.items() if k not in {'token','check_token','admin_passcode'}}
 if isinstance(x,list):return [safe(v) for v in x]
 return x
def run(qroot,index):
 plan=json.loads((qroot/'SOURCE-COLLECTION100.json').read_text(encoding='utf-8'))
 case=plan['organizations'][index];directory=qroot/'native100'/case['case'];report={'organization_name':case['name'],'ein':case['ein'],
  'mode':'offline original-source replay','fresh_live_product_validation':False,'source_input_mutations':[],
  'queries':[],'missing_captures':[],'passed':False,'qualified':False,
  'boundary':'Native original search HTTP bodies and detail DOM/pixels. Browser navigation and local authentication are test doubles. External discovery is outside this replay.'}
 if not directory.exists():raise ValueError('No source directory')
 searches={};details={};source_files=[]
 for p in sorted(directory.rglob('search-*.json')):
  d=json.loads(p.read_text(encoding='utf-8'))
  if d.get('query') and d.get('response'):
   if json.loads(d['request']['body'])['entityName']!=d['query']:raise ValueError('Captured request identity mismatch')
   previous=searches.get(d['query'])
   if previous is None or d.get('observed_at','')>previous[1].get('observed_at',''):searches[d['query']]=(p,d)
   source_files.append({'path':str(p),'sha256':digest(p)})
 for p in sorted(directory.rglob('detail-*.json')):
  d=json.loads(p.read_text(encoding='utf-8'));image=p.with_suffix('.png')
  visible=p.with_name(p.stem+'-visible.png')
  if visible.exists():image=visible
  if image.exists():
   previous=details.get(d['fields']['Filing Number'])
   if previous is None or d.get('observed_at','')>previous[1].get('observed_at',''):details[d['fields']['Filing Number']]=(p,d,image)
   source_files.append({'path':str(p),'sha256':digest(p),'image_sha256':digest(image)})
 assets=qroot/'public-source-assets';manifest=json.loads((assets/'MANIFEST.json').read_text())
 assetmap={a['url']:a for a in manifest if a.get('file')}
 main=next(a for a in manifest if a['type']=='Document')
 report['source_files']=source_files
 report['runtime_sha256']={f:digest(ROOT/f) for f in ['registry_snapshot_server.py','deployment/staging_connector/registry-content.js','deployment/staging_connector/registry-ms-main.js','deployment/staging_connector/registry-worker.js']}
 original_content=(ROOT/'deployment/staging_connector/registry-content.js').read_text(encoding='utf-8')
 current=[None];omitted=[];unexpected=[];parsed=[];identity_missing=[];network_attempts=[]
 with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw,ExitStack() as stack:
  browser=pw.chromium.launch(headless=True);stack.callback(browser.close);context=browser.new_context()
  def route(r):
   url=urldefrag(r.request.url)[0]
   if url==URL:
    r.fulfill(status=200,content_type='text/html',body=(assets/main['file']).read_bytes());return
   if url in assetmap:
    a=assetmap[url];r.fulfill(status=200,content_type='text/javascript' if a['type']=='Script' else 'text/css',body=(assets/a['file']).read_bytes());return
   if url.endswith('/ExecuteSearch'):
    name=r.request.post_data_json.get('entityName');item=searches.get(name)
    if item is None:unexpected.append({'url':url,'query':name});r.abort();return
    p,d=item
    if r.request.post_data_json!=json.loads(d['request']['body']):unexpected.append({'query':name,'reason':'native request changed'});r.abort();return
    # Preserve the observed response interval where it was captured. An
    # instantaneous local fulfillment is a separate synthetic timing control,
    # not a faithful replay of a source response that took one or two seconds.
    delay=max(0,d.get('elapsed_ms',0))/1000
    if delay:time.sleep(delay)
    response=d['response'];r.fulfill(status=response['status'],content_type=response['mime'],body=response['body']);return
   if '/ViewXSLTFileByName.aspx?' in url:
    # The source's original click handler chooses the FilingId. Bind that
    # actual GUID back to its independently captured original source row.
    match=re.search(r'(?:\?|&)FilingId=([^&]+)',url)
    rows=[row for _,d in searches.values() for row in d.get('rows',[])]
    row=next((row for row in rows if str(row.get('FilingId'))==(match[1] if match else '')),None)
    item=details.get(str(row['FilingFileNumber'])) if row else None
    if item:r.fulfill(status=200,content_type='text/html',body=item[1]['html']);return
    unexpected.append({'url':url,'reason':'missing original detail DOM'});r.abort();return
   # Off-scope presentation/telemetry/security scripts are never contacted.
   # Blocking these locally does not establish real source access or security readiness.
   omitted.append(url);r.abort()
  context.route('**/*',route);page=context.new_page();page_errors=[];page.on('pageerror',lambda e:page_errors.append(str(e)))
  page.add_init_script("window.chrome={runtime:{id:'offline-ms',onMessage:{addListener(fn){window.msReader=fn}}}};window.localRead=m=>new Promise(resolve=>msReader(m,{id:'offline-ms'},resolve));")
  page.goto(URL,wait_until='load');page.add_script_tag(content=(ROOT/'deployment/staging_connector/registry-ms-main.js').read_text(encoding='utf-8'));page.add_script_tag(content=original_content)
  store=snapshots.SQLiteStore(Path(tmp)/'sources.sqlite');stack.enter_context(patch.object(snapshots,'STORE',store))
  origin='https://fixture-final-four.onrender.com';stack.enter_context(patch.object(master,'trial_identity',return_value={'origin':origin,'permanent_staging':True}))
  stack.enter_context(patch.object(master,'is_verified_internal_passcode',return_value=True));stack.enter_context(patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-source-replay-key'*3));stack.enter_context(patch.object(master,'log_event'))
  identity_file=qroot/'identity-api100'/(case['ein']+'.json')
  if identity_file.exists():
   identity_capture=json.loads(identity_file.read_text(encoding='utf-8'))
   if identity_capture.get('http_status')!=200 or re.sub(r'\D','',str(identity_capture.get('data',{}).get('ein','')))!=case['ein']:raise ValueError('Identity fixture is not bound to this EIN')
   for source in identity_capture['data'].get('sources',[]):
    if source.get('source') and (source.get('organization_records') is not None or source.get('address') is not None):
     master.IDENTITY_SOURCE_CACHE[master.identity_source_cache_key(source['source'],case['ein'])]=(time.time()+3600,source)
   report['identity_input_capture']={'path':str(identity_file),'sha256':digest(identity_file),'boundary':'Original normalized provider records retained by normal name-discovery API, not a fresh provider request during replay.'}
  identity_http={}
  for f in (qroot/'identity-http100'/case['ein']).glob('*.json'):
   item=json.loads(f.read_text(encoding='utf-8'))
   if item.get('status')==200:identity_http[item['url']]=base64.b64decode(item['body_base64'],validate=True)
  def identity_fetch(url,deadline,**kwargs):
   if kwargs.get('data') is None and url in identity_http:return identity_http[url]
   identity_missing.append({'url':url,'method':'POST' if kwargs.get('data') is not None else 'GET'})
   raise OSError('Identity source has no exact original capture for offline replay')
  stack.enter_context(patch.object(master,'identity_fetch',side_effect=identity_fetch))
  def no_network(*args,**kwargs):
   network_attempts.append(str(args[1:] if args and isinstance(args[0],socket.socket) else args)[:500])
   raise OSError('External network disabled during original-source replay')
  for method in ['create_connection','getaddrinfo']:stack.enter_context(patch.object(socket,method,side_effect=no_network))
  for method in ['connect','connect_ex']:stack.enter_context(patch.object(socket.socket,method,no_network))
  auth={'email':'local-qa@example.org','admin_passcode':'local-test-only','device_id':'offline-ms-source'}
  original_lookup=master.ms_browser_lookup
  report['detail_acquisition_hints']=[]
  def observed_lookup(org,evidence,alternate_names=(),**kwargs):
   def observed_evidence(query):
    if query.get('operation')=='detail':
     # Passive debugging hint only: retain source-derived candidates already
     # computed by the unchanged master. This never supplies absent evidence,
     # alters a decision, or counts as a successful test.
     caller=sys._getframe(1)
     rows=caller.f_locals.get('possible_on_page',[]) if not caller.f_locals.get('accepted') else caller.f_locals['accepted']
     for row in rows[:10]:
      hint={'identifier':row['identifier'],'name':row['name']}
      if hint not in report['detail_acquisition_hints']:report['detail_acquisition_hints'].append(hint)
    return evidence(query)
   return original_lookup(org,observed_evidence,alternate_names,**kwargs)
  stack.enter_context(patch.object(master,'ms_browser_lookup',side_effect=observed_lookup))
  def request(payload):return master.final_four_connector_request(auth|payload,origin)
  code,response=request({'action':'start','state':'MS','organization_name':case['name'],'ein':case['ein'],'mode':'standard','alternate_names':case.get('reviewed_aliases',[])})
  job=None;reader_steps=[]
  for n in range(60):
   if response.get('phase')!='search':break
   query=response['query'];report['queries'].append(query);operation=query['operation'];snapshot=None
   item=searches.get(query['name']) if operation=='search' else details.get(query['identifier'])
   if item is None:report['missing_captures'].append(query);break
   if operation=='search':
    collected=page.evaluate('m=>localRead(m)',{'action':'registry-ms','query':query,'requireFreshGrid':n>0,'requireConfirmedResponse':True,'budgetMs':30000})
   else:
    collected=page.evaluate('m=>localRead(m)',{'action':'registry-ms','query':query,'budgetMs':20000})
    if collected.get('ok'):
     p,d,image=item;snapshot={'query':query,'source_url':URL,'captured_at':time.time(),'public_text':d['text'],'image':base64.b64encode(image.read_bytes()).decode()}
   reader_steps.append({'query':query,'ok':collected.get('ok'),'reason':collected.get('reason'),'diagnostic':collected.get('ms_diagnostic')})
   worker_input={'query':query,'source':collected,'snapshot':snapshot,'job':job,'command_id':response['query_id'],'now_ms':int(time.time()*1000),'remaining_ms':max(1000,response.get('lookup_remaining_ms',300000))}
   executed=subprocess.run(['node',str(ROOT/'testing/replay_ms_worker_step.cjs')],input=json.dumps(worker_input),capture_output=True,text=True,encoding='utf-8',check=True)
   worker=json.loads(executed.stdout);job=worker['job'];collected=worker.get('result') or {'ok':False,'reason':worker.get('error','NY_CONNECTOR_INCOMPLETE')}
   payload={'action':'advance' if collected.get('ok') else 'fail','query_id':response['query_id'],'check_token':response['check_token']}
   if collected.get('ok'):
    payload['evidence']=collected['evidence'];parsed.append(collected['evidence'])
    if snapshot:payload['state_snapshot']=snapshot
   else:payload['reason']=collected['reason']
   code,response=request(payload)
   if code!=200:raise ValueError('Signed master continuation rejected: '+str(safe(response)))
  report.update(phase=response.get('phase'),reader_steps=reader_steps,omitted_off_scope_assets=sorted(set(omitted)),unexpected_source_requests=unexpected,external_requests_sent=0,page_errors=page_errors,
   replay_response_timing='Original observed elapsed_ms where available; not a live speed measurement. Missing capture timing remains immediate and is disclosed.',
   captures_without_response_timing=[str(p) for p,d in searches.values() if 'elapsed_ms' not in d])
  if response.get('phase')=='complete':report['result']=safe(response['result'])
  report['identity_decision_controls']=[]
  if response.get('phase')=='complete' and response['result'].get('identity_review',{}).get('candidates'):
   original=response['result'];review=original['identity_review']
   if len(review['candidates'])>3:raise ValueError('Customer received more than three identity choices')
   # Exercise the actual signed local decision handler while its original
   # source archive still exists. These isolated hypothetical decisions do
   # not change the preserved first result or certify a candidate identity.
   rejected=None;token=review['token']
   for candidate in review['candidates']:
    rejected=master.resolve_identity_review({'token':token,'ein':original['ein'],'state':'MS',
      'candidate_id':candidate['id'],'action':'reject'},auth['email'],auth['device_id'])
    token=rejected.get('identity_review',{}).get('token',token)
   if review['search_complete'] and rejected['status']!='Not Registered':raise ValueError('Completed all-reject decision lost negative coverage')
   if not review['search_complete'] and rejected['status']=='Not Registered':raise ValueError('Incomplete rejection became a definitive negative')
   report['identity_decision_controls'].append({'action':'reject all','status':rejected['status'],
     'search_complete':review['search_complete'],'scope':'Actual signed handler, isolated local user-decision control using original candidates; not a new independently verified organization.'})
   for candidate in review['candidates']:
    accepted=master.resolve_identity_review({'token':review['token'],'ein':original['ein'],'state':'MS',
      'candidate_id':candidate['id'],'action':'accept'},auth['email'],auth['device_id'])
    if accepted.get('matched_registry_identifier')!=candidate['identifier']:raise ValueError('Acceptance selected another filing')
    if not candidate.get('evidence_url') or accepted.get('evidence_url')!=candidate['evidence_url']:raise ValueError('Acceptance lost original candidate evidence')
    cleared=master.resolve_identity_review({'token':accepted['identity_review']['token'],'ein':original['ein'],'state':'MS',
      'candidate_id':candidate['id'],'action':'clear'},auth['email'],auth['device_id'])
    report['identity_decision_controls'].append({'action':'hypothetical accept then clear','identifier':candidate['identifier'],
      'original_raw_status':candidate['raw_status'],'accepted_status':accepted['status'],
      'accepted_raw_status':accepted.get('raw_status_text'),'accepted_comments':accepted.get('comments'),
      'accepted_evidence_url':accepted.get('evidence_url'),
      'cleared_status':cleared['status'],'scope':'Software branch control only; does not certify this candidate belongs to the requested organization.'})
  # Source review and condition breadth are separate gates. A functional
  # completion must not silently certify independent accuracy or readable pixels.
  report['missing_identity_captures']=identity_missing;report['blocked_network_attempts']=network_attempts
  report['protocol_completed']=response.get('phase')=='complete' and not report['missing_captures'] and not unexpected and not identity_missing and not network_attempts
  report['parsed_evidence']=parsed
  # Exercise the real saved-evidence integrity check and PDF rendering before
  # temporary local storage is released. Compare decoded embedded pixels with
  # the exact original capture; readability/identity review remain separate.
  report['saved_evidence_validation']=[]
  report['nonvisual_history_records']=[]
  with closing(sqlite3.connect(store.path)) as db: snapshot_ids=[r[0] for r in db.execute('SELECT id FROM snapshots')]
  if snapshot_ids:
   from PIL import Image
   from pypdf import PdfReader
   pdfdir=directory/'PDF-REPLAY';pdfdir.mkdir(exist_ok=True)
   for ident in snapshot_ids:
    meta,raw,_=store.load(ident)
    if meta.get('kind') not in {'image','image_pages','source_pdf'}:
     report['nonvisual_history_records'].append({'kind':meta.get('kind'),'sha256':hashlib.sha256(raw).hexdigest()})
     if ident in report.get('result',{}).get('evidence_url',''):raise ValueError('Public evidence URL points to nonvisual history')
     continue
    archived_meta,pdf=snapshots.saved_pdf(ident,store)
    pdfhash=hashlib.sha256(pdf).hexdigest();target=pdfdir/(pdfhash+'.pdf')
    target.write_bytes(pdf)
    expected=[raw] if meta['kind']=='image' else [base64.b64decode(v,validate=True) for v in json.loads(raw)] if meta['kind']=='image_pages' else []
    reader=PdfReader(io.BytesIO(pdf));embedded=[image for page in reader.pages for image in page.images]
    equal=len(expected)==len(embedded) and bool(expected)
    for original,embedded_image in zip(expected,embedded):
     obj=embedded_image.indirect_reference.get_object();encoded=obj.get_data()
     with Image.open(io.BytesIO(original)) as a:
      if a.format=='JPEG' and '/DCTDecode' in str(obj.get('/Filter')):
       # page.images.data can re-encode JPEG during extraction. The PDF's
       # decoded stream retains the original compressed JPEG bytes exactly.
       equal=equal and encoded==original
      else:
       b=embedded_image.image;ar,br=a.convert('RGB'),b.convert('RGB');equal=equal and ar.size==br.size and ar.tobytes()==br.tobytes()
    report['saved_evidence_validation'].append({'snapshot_id':ident,'pdf_path':str(target),'pdf_sha256':pdfhash,'source_sha256':meta.get('source_sha256'),
     'state_bound':meta.get('state')=='MS','ein_bound':re.sub(r'\D','',str(meta.get('ein','')))==case['ein'],
     'pages':len(reader.pages),'original_pixels_preserved':equal,'readability_independently_reviewed':False})
 receipt=directory/'LOCAL-REPLAY.json'
 if receipt.exists():
  previous=receipt.read_bytes();(directory/('REPLAY-HISTORY-'+hashlib.sha256(previous).hexdigest()+'.json')).write_bytes(previous)
 receipt.write_text(json.dumps(safe(report),indent=2,default=str),encoding='utf-8')
 return {'case':case['case'],'name':case['name'],'protocol_completed':report['protocol_completed'],'status':report.get('result',{}).get('status'),'missing':report['missing_captures'],'qualified':False}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('index',type=int);a=p.parse_args()
 print(json.dumps(run(a.root,a.index-1)),flush=True)
