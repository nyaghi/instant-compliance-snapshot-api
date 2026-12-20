"""Verify bounded readiness recovery from an original blocked/completed document pair."""
import argparse,hashlib,json,re,subprocess
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
def stamp(value):return int(datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()*1000)
def run(directory):
    directory=Path(directory).resolve()
    ledger=json.loads((directory/'SOURCE-RECOVERY-OBSERVATIONS.json').read_text(encoding='utf-8'))
    pair=next(p for p in ledger if p['source_url'].endswith('/Charities_Results'))
    first=Path(pair['first']);after=Path(pair['after'])
    original=[json.loads(p.read_text(encoding='utf-8')) for p in [first,after]]
    interval=stamp(original[1]['captured_at'])-stamp(original[0]['captured_at'])
    assert original[0]['source_url']==original[1]['source_url']
    assert interval==pair['observed_interval_ms'] and interval>0
    match=re.search(r'Words:\s+(Starting With|All Words|Exact)\s+Organization Name\s+(.+?)\s+Search\s*Time',original[1]['public_text'],re.S)
    assert match
    query={'state':'NC','operation':'search','name':re.sub(r'\s+',' ',match[2]).strip()}
    if match[1]!='Starting With':query['search_mode']={'All Words':'ALL_WORDS','Exact':'EXACT_MATCH'}[match[1]]
    source=(ROOT/'deployment/staging_connector/registry-content.js').read_text(encoding='utf-8')
    marker='  async function handle(m) {';assert source.count(marker)==1
    source=source.replace(marker,'  globalThis.NCReadinessReplay={handle};\n'+marker)
    observations=[];external=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        for data in original:
            context=browser.new_context();page=context.new_page()
            def route(request):
                if request.request.is_navigation_request() and request.request.url==data['source_url']:
                    request.fulfill(status=200,content_type='text/html',body='<meta charset="utf-8">'+data.get('document_html',data.get('main_html','')))
                else:external.append(request.request.url);request.abort()
            # Local extension-install boundary, before document execution.
            # The original document (including its CSP) remains unchanged.
            context.add_init_script("window.chrome={runtime:{id:'offline-original-readiness',onMessage:{addListener(){}}}};"+source)
            context.route('**/*',route);page.goto(data['source_url'])
            observations.append(page.evaluate("query=>NCReadinessReplay.handle({action:'registry-ready',query})",query))
            context.close()
        browser.close()
    assert observations[0]['ready'] is False and observations[0]['verification_pending'] is True
    assert observations[1]['ready'] is True and observations[1]['verification_pending'] is False
    value={'first':observations[0],'after':observations[1],'interval_ms':interval,'start_ms':stamp(original[0]['captured_at']),'query':query}
    result=subprocess.run(['node',str(ROOT/'testing/replay_nc_readiness_step.cjs')],input=json.dumps(value),capture_output=True,text=True,encoding='utf-8',check=True)
    worker=json.loads(result.stdout)
    expected_success=interval<45000
    assert bool(worker.get('result'))==expected_success,worker
    if expected_success:assert worker['result']==observations[1] and interval<=worker['elapsed_ms']<45000
    else:assert worker['error']=='NY_CONNECTOR_NC_VERIFICATION_PENDING' and worker['elapsed_ms']==45000
    receipt={'passed':True,'successful_bounded_readiness_recovery':expected_success,'live_product_validation':False,
             'condition_scope':'Passive readiness recovery; not post-output retry resolution or measured live product timing.',
             'query':query,'observed_interval_ms':interval,'original_observations':observations,'worker':worker,
             'runtime_sha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ['deployment/staging_connector/registry-content.js','deployment/staging_connector/registry-worker.js']},
             'source_files':[{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}for p in [first,after]],
             'external_requests_sent':0,'blocked_embedded_requests':external}
    (directory/'READINESS-RECOVERY-REPLAY.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
    print(json.dumps({'case':directory.name,'passed':True,'recovered':expected_success,'original_interval_ms':interval,'worker_elapsed_ms':worker['elapsed_ms']}))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('directory');run(parser.parse_args().directory)
