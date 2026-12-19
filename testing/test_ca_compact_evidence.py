"""Offline original-layout replay; no live registry or user browser access."""
import contextvars
import copy
from datetime import date, timedelta
import html
import json
from pathlib import Path
import re
import sys
import threading
import time
from types import SimpleNamespace

from playwright.sync_api import sync_playwright
from deployment import source_visual_adapters as adapters, state_snapshots


def panel(name, number, identity):
    entity, status, initial = identity
    fields = ['Entity Related', name+' - '+entity, 'Registration Number', number,
              'Registration Type', 'Charitable Organization', 'Registration Status', status,
              'Initial Registration Date', date.fromisoformat(initial).strftime('%m/%d/%Y'),
              'Current Registration Year', 'Compliance Status', 'CHARITABLE ORGANIZATION DETAILS']
    return '\n'.join(fields)


def adverse_checks(text, name, number, identity):
    check = adapters.ca_registration_without_expiration
    assert check(text, name, number, identity=identity)
    text='\n'.join(line.strip() for line in text.splitlines() if line.strip())
    assert not check(text, name, number)
    variants = [text.replace(number, number+'9'), text.replace(name, name+' Other'),
                text.replace(identity[0], identity[0]+'9'),
                text.replace('Registration Type\nCharitable Organization', 'Registration Type\nCommercial Fundraiser'),
                text.replace('Initial Registration Date', 'Missing Initial Date'),
                text.replace('Compliance Status', 'Current Expiration Date'),
                text.replace('Current Registration Year', 'Missing Year Label'),
                text.replace('Registration Number', 'Registration Number\nRegistration Number')]
    for changed in variants:
        assert not check(changed, name, number, identity=identity), changed
    for wrong in [(identity[0], 'Pending', identity[2]),
                  (identity[0], identity[1], '1900-01-01'),
                  (identity[0]+'9', identity[1], identity[2])]:
        assert not check(text, name, number, identity=wrong)


def browser_case(browser, pw, org, index, status, *, bad_identity=False, blocked=False,
                 changed_after_capture=False, with_expiration=False):
    name=org['name']; ein=re.sub(r'\D','',org['ein'])
    number='CT'+str(7000000+index)
    identity=(str(8000000+index),status,(date(2010,1,1)+timedelta(days=index)).isoformat())
    text=panel(name,number,identity)
    if with_expiration:text=text.replace('Current Registration Year','Current Expiration Date\n12/31/2027\nCurrent Registration Year')
    url='https://ca-rcf.evokeplatform.com/app/publicPortal/registrationDetails/'+str(9000000+index)
    document='<h1>OFFLINE MODELED FIXTURE — NOT LIVE STATE EVIDENCE</h1><div class="formio-form">'
    for line in text.splitlines():
        cls=' class="formio-component-registrationNumber"' if line=='Registration Number' else ''
        document+='<p'+cls+'>'+html.escape(line)+'</p>'
    document+='</div>'
    if blocked:document+='<p>Verify you are human</p>'
    requests=[]
    class Borrowed:
        def close(self):pass
        def new_context(self,**options):
            context=browser.new_context(**options)
            def route(r):
                requests.append(r.request.url)
                assert r.request.url==url, r.request.url
                r.fulfill(status=200,content_type='text/html; charset=utf-8',body=document)
            context.route('**/*',route)
            if changed_after_capture:
                original=context.new_page
                def new_page():
                    page=original();shot=page.screenshot
                    def screenshot(**kwargs):
                        raw=shot(**kwargs)
                        page.get_by_text(number,exact=True).evaluate('(e)=>e.textContent="WRONG RECORD"')
                        return raw
                    page.screenshot=screenshot
                    return page
                context.new_page=new_page
            return context
    class PW:
        def __enter__(self):return pw
        def __exit__(self,*args):pass
    master=SimpleNamespace(trial_identity=lambda:True,
        LAB_LOOKUP_MODE_CONTEXT=contextvars.ContextVar('mode',default='standard'),
        BROWSER_LOOKUP_SEMAPHORE=threading.BoundedSemaphore(1),
        checker=SimpleNamespace(sync_playwright=lambda:PW()),
        launch_lookup_browser=lambda *args,**kwargs:Borrowed())
    result=dict(state='CA',ein=ein,success=True,status='Delinquent' if status=='Delinquent' else 'Closed / Withdrawn / Canceled',
                matched_registry_name=name,matched_registry_identifier=number,organization_name=name)
    original=copy.deepcopy(result)
    run=state_snapshots.CaptureRun(name,ein,'CA')
    run.source_detail_hints[number]=dict(name=name,url=url,
        ca_registration_identity=(identity[0],status,'1900-01-01') if bad_identity else identity)
    adapters.capture_selected_ca_source(master,result,run,time.monotonic()+40)
    assert result==original, 'Evidence capture changed status or identity'
    assert requests==[url], requests
    return run,run.visual_adapter_facts[-1]


def main(root):
    root=Path(root)
    source=json.loads((root/'FRESH-TEST-SOURCE.json').read_text(encoding='utf-8'))['values']
    cases=[]; seen=set()
    for row in source[1:]:
        if len(row)<2:continue
        ein=re.sub(r'\D','',str(row[1]))
        if len(ein)!=9 or ein in seen or not str(row[0]).strip():continue
        seen.add(ein);cases.append(dict(name=str(row[0]).strip(),ein=ein))
        if len(cases)==500:break
    assert len(cases)==500
    # Original official text, including its actual selected entity/status/date.
    for file,name,number,identity in [
        ('50BY40-OFFICIAL-DOM.json','50BY40, INC.','CT0282072',('6638222','Delinquent','2022-10-10')),
        ('REACT-OFFICIAL-DOM.json','REACT THYROID FOUNDATION INC','CT0186573',('5954162','Not Registered','2012-09-12'))]:
        text=json.loads((root/'ca-missing-expiration'/file).read_text(encoding='utf-8'))['text']
        adverse_checks(text,name,number,identity)
    started=time.monotonic();out=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        try:
            for i,org in enumerate(cases):
                status='Delinquent' if i%2==0 else 'Not Registered'
                identity=(str(8000000+i),status,(date(2010,1,1)+timedelta(days=i)).isoformat())
                adverse_checks(panel(org['name'],'CT'+str(7000000+i),identity),org['name'],'CT'+str(7000000+i),identity)
                run,fact=browser_case(browser,pw,org,i,status)
                assert len(run.documents)==1 and fact['outcome']=='captured',fact
                assert fact['expiration_field_omitted'] and not fact.get('initialization_continuation'),fact
                assert fact['label_wait_seconds'].get('Current Expiration Date',0)==0,fact
                out.append(dict(ein=org['ein'],status=status,outcome=fact['outcome'],ms=fact['total_ms']))
                if (i+1)%25==0:print(f'{i+1}/500 isolated CA browser replays passed',flush=True)
            for kwargs in [dict(bad_identity=True),dict(blocked=True),dict(changed_after_capture=True)]:
                run,fact=browser_case(browser,pw,cases[0],501,'Delinquent',**kwargs)
                assert not run.documents, fact
            run,fact=browser_case(browser,pw,cases[0],502,'Delinquent',with_expiration=True)
            assert len(run.documents)==1 and not fact.get('expiration_field_omitted'),fact
        finally:browser.close()
    report=dict(passed=True,kind='Offline source-layout replay in isolated Chromium; all network intercepted',
                state='CA',distinct_organizations=500,actual_failed_source_layouts=2,
                identity_adverse_checks_per_organization=11,browser_adverse_controls=3,
                displayed_expiration_control=True,status_and_identity_unchanged=True,
                added_source_requests=0,unchanged_time_budget=True,seconds=time.monotonic()-started,cases=out)
    (root/'ca-missing-expiration'/'LOCAL500.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='cases'},indent=2))


if __name__=='__main__':main(sys.argv[1])
