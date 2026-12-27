from pathlib import Path
from datetime import date,datetime
import base64, calendar, collections, hashlib, json, re

Q=Path(__file__).parent
SOURCE=Path(r'C:/Users/nyagh/AppData/Local/CharityClarityQA/control-repairs-20261223')
load=lambda p:json.loads(p.read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
norm=lambda s:re.sub(r'[^a-z0-9]','',str(s or '').casefold())
summary=load(Q/'FULL-REPLAY-SUMMARY.json')
assert summary['distinct_organizations']==summary['passed']==102
cohort_eins={e['ein']for e in summary['organizations']}
visual=[v for v in load(SOURCE/'OK-VISUAL-SOURCE-FIELDS.json')if v['organization']['ein']in cohort_eins]
today=date.today()
month=today.month+6
year=today.year+(month-1)//12
month=(month-1)%12+1
cutoff=date(year,month,min(today.day,calendar.monthrange(year,month)[1]))
def expected_status(iso):
    due=date.fromisoformat(iso)
    return 'Delinquent' if due<today else 'Upcoming Filing' if due<=cutoff else 'Current'

facts=collections.defaultdict(list)
for v in visual:
    p=Path(v['original_packet'])
    assert sha(p)==v['original_packet_sha256']
    j=load(p);o=j['request']['outcome']
    details=([o['detail']] if o.get('detail') else [])+o.get('candidate_details',[])
    originals=[a for d in details for a in d.get('source_originals',[])
               if a['document']==v['document']]
    assert any(hashlib.sha256(base64.b64decode(a['base64'])).hexdigest()==v['source_sha256']
               for a in originals), ('Missing independently read exact source PDF',v['organization']['ein'],v['document'])
    facts[(v['organization']['ein'],v['identifier'])].append(v)

reports=[];seen=set();hashes=set();date_audits=[];required_dates=[];source_conflicts=[]
for entry in summary['organizations']:
    p=Q/'cases'/str(entry['number']).zfill(3)/'CURRENT-MASTER-REPLAY.json'
    j=load(p);org=j['organization'];ein=org['ein'];assert ein not in seen;seen.add(ein)
    assert j['passed'] and j['network_blocked'];hashes.add(j['candidate_hash'])
    errors=[]
    for attempt in j['attempts']:
        source=Path(attempt['original_file']);assert sha(source)==attempt['source_sha256']
        packet=load(source);o=packet['request']['outcome'];result=attempt['result']
        if 'status' not in result:
            assert result.get('phase')=='inspect-filings' and 1<=len(result['filings'])<=3
            assert not any(k in result for k in ['success','computed_due_date'])
            continue
        assert result['ein']==ein and result['state']=='OK'
        for archive in attempt['archives']:
            assert archive['original_page_content_preserved'] and Path(archive['path']).read_bytes().startswith(b'%PDF-')
        if result.get('status')=='Not Registered':
            assert o['phase']=='complete' and result.get('search_history_url')
            assert all(r['phase']==('rows' if r['rows'] else 'empty')for r in o['receipts'])
        if attempt.get('ui_controls'):
            assert 1<=attempt['ui_controls']['choiceCount']<=3
            assert attempt['ui_controls']['fullSignedSetUnchanged']
        for decision in attempt['decision_controls']:
            assert decision['cleared_status']=='Unable to Confirm'
            if not decision['search_complete']:assert decision['rejected_status']!='Not Registered'
        candidates=attempt.get('confirmation',{}).get('candidates',[])
        checks=[dict(identifier=result.get('matched_registry_identifier'),
                     due=result.get('computed_due_date'),status=result.get('status'),
                     document_match=result.get('raw_status_text',''))]
        checks += [dict(identifier=c['identifier'],due=c.get('expiration'),
                        status=next((d['accepted_status']for d in attempt['decision_controls']
                                     if d['identifier']==c['identifier']),None),document_match='')for c in candidates]
        for c in checks:
            # Require the readable latest certificate's date even if the product
            # returned no date. Do not demand dates from discarded identities or
            # substitute an old certificate for a later controlling state action.
            details=([o['detail']]if o.get('detail')else[])+o.get('candidate_details',[])
            detail=next((d for d in details if d['identifier']==c['identifier']),None)
            if detail and detail.get('rows') and c['status']in ['Current','Upcoming Filing','Delinquent','Unable to Confirm']:
                rows=[(datetime.strptime(r['date'],'%B %d, %Y').date(),r)for r in detail['rows']]
                latest=max(d for d,r in rows)
                documents={r['document']for d,r in rows if d==latest}
                captured={a['document']for a in detail.get('source_originals',[])}
                applicable=[v for v in facts.get((ein,c['identifier']),[])if v['document']in documents&captured]
                expected_dates={v['visually_read_expiration']for v in applicable if v.get('name_readable')and v.get('expiration_readable')}
                if len(expected_dates)==1:
                    expected=next(iter(expected_dates))
                    required_dates.append(dict(ein=ein,identifier=c['identifier'],expected=expected,returned=c['due'],source_documents=sorted(v['document']for v in applicable)))
                    if c['due']!=expected:
                        errors.append('Readable latest certificate date omitted or changed: '+str(c['identifier'])+' expected '+expected+' returned '+str(c['due']))
                elif len(expected_dates)>1:
                    source_conflicts.append(dict(ein=ein,identifier=c['identifier'],dates=sorted(expected_dates),note='Actual conflicting latest certificates; no single date invented.'))
            if not c['due']:continue
            possible=[v for v in facts.get((ein,c['identifier']),[])
                      if not c['document_match']or v['document']in c['document_match']]
            if not possible:
                errors.append('No independent original-certificate visual date fact for '+str(c['identifier']))
                continue
            matching=[v for v in possible if v.get('visually_read_expiration')==c['due']]
            if not matching:
                errors.append('Date differs from independently read certificate: '+str(c['identifier'])+' '+c['due'])
                continue
            if c['status']!=expected_status(c['due']):
                errors.append('Calendar status differs from independent source date: '+str(c))
            date_audits.append(dict(ein=ein,identifier=c['identifier'],due=c['due'],status=c['status'],
                source_document=matching[0]['document'],source_sha256=matching[0]['source_sha256']))
    reports.append(dict(ein=ein,name=org['name'],number=org['number'],passed=not errors,errors=errors,
        final_label=j['assembled_client_replay']['finalLabel'],attempts=len(j['attempts']),
        originals=sum(len(a['archives'])for a in j['attempts'])))

lock=load(Q/'RUNTIME-LOCK.json')
assert len(hashes)==1
assert next(iter(hashes))==hashlib.sha256(b''.join(Path(f).read_bytes()for f in lock)).hexdigest()
assert all(sha(Path(f))==h for f,h in lock.items())
report=dict(mode='Independent source PDF hash/readability provenance and printed expiration/calendar audit of offline complete affected-path replays; not fresh live accuracy.',
    as_of=str(today),distinct_organizations=len(seen),passed=sum(r['passed']for r in reports),
    failed=[r for r in reports if not r['passed']],status_counts=dict(collections.Counter(r['final_label']for r in reports)),
    source_visual_facts=len(visual),source_visual_distinct_organizations=len({v['organization']['ein']for v in visual}),
    required_source_date_checks=required_dates,source_date_conflicts=source_conflicts,
    date_audits=date_audits,organizations=reports,local_gate_passed=False,
    limitations=['Signed identity choices test conservative behavior; their identity has not been independently accepted for the user.',
                'Completed Oklahoma negative searches follow the existing first-page/three-name contract, not an exhaustive registry census.'])
(Q/'INDEPENDENT-SOURCE-AUDIT.json').write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items()if k not in ['organizations','date_audits','required_source_date_checks']},indent=2))
assert report['passed']==102,report['failed']
