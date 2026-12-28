"""Account only for reviewed original-source bundles replayed on this candidate."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import sys
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from testing.validation_evidence_gate import evaluate

RUNTIME=['registry_snapshot_server.py','deployment/staging_connector/registry-content.js',
         'web-staging/identity-review.js','deployment/nc_selected_history.py',
         'deployment/nc_history_rebind.py','deployment/nc_rate_limit_recovery.py',
         'deployment/staging_connector/registry-worker.js','deployment/staging_connector/protocol.js']
CONDITIONS=['positive_matches','completed_negatives','issued_records','unissued_records',
            'known_statuses_and_record_types','aliases_and_legal_name_changes','different_locations',
            'filing_histories','conflicting_identities','competing_records','missing_fields',
            'pagination','source_blocks','automatic_recovery','signed_confirmation','educational_exemption',
            'incomplete_search']


def refresh(root):
    root=Path(root).resolve()
    hashes={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()for name in RUNTIME}
    candidate='working-tree-runtime-sha256:'+hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    manifest={'evidence_roots':[str(root)],'affected_states':['NC'],'candidate_commit':candidate,
              'official_domains':{'NC':['www.sosnc.gov']},'required_source_conditions':{'NC':CONDITIONS},
              'minimum_condition_examples':3,'cases':[]}
    excluded=[]
    for case_path in sorted(root.glob('*/CASE.json')):
        directory=case_path.parent
        try:
            case=json.loads(case_path.read_text(encoding='utf-8'))
            if case.get('counts_toward_500')is False or case.get('synthetic_identity_input')is True:
                raise ValueError('supplemental control is not an independently evidenced organization')
            replay=json.loads((directory/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))
            review=json.loads((directory/'EVIDENCE-REVIEW.json').read_text(encoding='utf-8'))
            if replay.get('reviewed_alternate_names',[])!=case.get('reviewed_alternate_names',[]):
                raise ValueError('reviewed identity inputs changed after replay')
            if case.get('reviewed_alternate_names'):
                path=directory/case['reviewed_name_provenance']
                provenance=json.loads(path.read_text(encoding='utf-8'));original=Path(provenance['source_path'])
                if not original.is_absolute():original=directory/original
                if (hashlib.sha256(path.read_bytes()).hexdigest()!=replay.get('reviewed_name_provenance_sha256')
                        or provenance['reviewed_names']!=case['reviewed_alternate_names']
                        or hashlib.sha256(original.read_bytes()).hexdigest()!=replay.get('reviewed_name_source_sha256')):
                    raise ValueError('reviewed alternate-name provenance changed after replay')
            for observation in replay.get('identity_source_replays',[]):
                path=Path(observation['receipt']);saved=json.loads(path.read_text(encoding='utf-8'))
                body=(path.parent/saved['response_file']).read_bytes()
                if (saved['source_url']!=observation['source_url']
                        or hashlib.sha256(body).hexdigest()!=observation['response_sha256']
                        or saved['response_sha256']!=observation['response_sha256']):
                    raise ValueError('original identity-source response changed after replay')
            evidence_reviewed=(review.get('original_image_stream_preserved') is True
                and review.get('visually_reviewed_original_and_pdf') is True)
            negative_reviewed=(case.get('source_expected',{}).get('negative') is True
                and review.get('original_capture_files_unchanged') is True
                and review.get('visually_reviewed_original_searches') is True)
            if (replay.get('passed')is not True or replay.get('replay_contract_version')!=4
                    or replay.get('source_input_mutations')!=[]
                    or replay.get('comments_evidence_link_checked')is not True
                    or replay.get('candidate_runtime_sha256')!=hashes
                    or replay.get('worker_replay',{}).get('revision')!='candidate'
                    or not replay.get('worker_replay',{}).get('steps')
                    or any(step.get('worker_source_sha256')!=hashes['deployment/staging_connector/registry-worker.js']
                           for step in replay.get('worker_replay',{}).get('steps',[]))
                    or not (evidence_reviewed or negative_reviewed)):
                raise ValueError('candidate, original pixels, or review gate incomplete')
            if evidence_reviewed:
                source_url=case['source_expected']['source_url']
                original=Path(replay['selected_captures'][source_url]).with_suffix('.png')
                image=original.read_bytes();pdf_path=directory/'replayed-original-profile.pdf'
                if hashlib.sha256(image).hexdigest()!=review.get('source_image_sha256'):
                    raise ValueError('original source pixels changed after visual review')
                if hashlib.sha256(pdf_path.read_bytes()).hexdigest()!=replay.get('evidence_pdf_sha256'):
                    raise ValueError('reviewed evidence PDF changed after replay')
                pdf=PdfReader(pdf_path)
                images=list(pdf.pages[0]['/Resources']['/XObject'].get_object().values())
                if len(images)!=1 or images[0].get_object().get_data()!=image:
                    raise ValueError('evidence PDF does not preserve the reviewed original image')
            # Bind the case to an actually exercised original search, not an
            # unused document or a renamed/copy-generated row set.
            query=next(q for q in replay['queries']if q['operation']=='search')
            key='search:'+query.get('search_mode','STARTS_WITH')+':'+query['name'].casefold()
            selected_path=replay['selected_captures'].get(key+':page1',replay['selected_captures'].get(key))
            if not selected_path:raise ValueError('actual selected source capture missing')
            matched=[]
            for source in replay['source_files']:
                path=Path(source['path']);data=json.loads(path.read_text(encoding='utf-8'))
                if path.read_bytes() and hashlib.sha256(path.read_bytes()).hexdigest()!=source['sha256']:
                    raise ValueError('original source changed after replay')
                echoed=re.search(r'Words:\s+(Starting With|All Words|Exact)\s+Organization Name\s+(.+?)\s+Search\s*Time',data['public_text'],re.S)
                mode={'Starting With':'STARTS_WITH','All Words':'ALL_WORDS','Exact':'EXACT_MATCH'}
                if (path==Path(selected_path) and echoed and mode[echoed[1]]==query.get('search_mode','STARTS_WITH')
                        and re.sub(r'\s+',' ',echoed[2]).strip().casefold()==query['name'].casefold()):
                    matched.append((path,data))
            if not matched:raise ValueError('original query capture missing')
            source,data=matched[0]
            if negative_reviewed:
                for q in replay['queries']:
                    if q['operation']!='search':continue
                    name='search:'+q.get('search_mode','STARTS_WITH')+':'+q['name'].casefold()
                    used=Path(replay['selected_captures'].get(name+':page1',replay['selected_captures'].get(name)))
                    png=used.with_suffix('.png')
                    if hashlib.sha256(png.read_bytes()).hexdigest()!=review.get('original_search_images',{}).get(png.name):
                        raise ValueError('original negative search pixels changed or were not reviewed')
            source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
            receipt=directory/'CAPTURE-RECEIPT.json'
            receipt.write_text(json.dumps({'organization_key':case['ein'],'state':'NC',
                'source_sha256':source_hash,'capture_method':'browser_registry_read','synthetic':False,
                'observed_at':data['captured_at'],'note':'Interactive original NC DOM and original screenshots; product execution is offline replay.'},indent=2),encoding='utf-8')
            stages={key:{'outcome':'passed'}for key in ['acquisition','parsing','identity','selection','status_dates','evidence']}
            stages['signed_confirmation']=({'outcome':'passed','note':'Original source candidates exercised through native local UI and signed local decisions; not a real user decision.'}
                if replay.get('native_match_control_exercised') else {'outcome':'not_applicable','reason':'No identity choice in this recorded scenario.'})
            stages['recovery']={'outcome':'not_applicable','reason':'This recorded scenario had no product recovery. Recovery coverage remains required elsewhere in the cohort.'}
            conditions=list(case.get('source_condition_tags',[]))
            if replay.get('first_result',{}).get('identity_review',{}).get('search_complete') is False:
                if (replay.get('incomplete_confirmation_warning_checked') is not True
                        or 'not all north carolina results could be verified' not in replay['final_result']['comments'].lower()):
                    raise ValueError('Incomplete-source warning was lost after signed confirmation')
                conditions=list(dict.fromkeys(conditions+['incomplete_search']))
            if 'conflicting_identities' in conditions:
                conflict=json.loads((directory/'IDENTITY-CONFLICT-REVIEW.json').read_text(encoding='utf-8'))
                if (conflict.get('requested_ein')!=case['ein']
                        or conflict.get('adverse_ein')==case['ein']
                        or conflict.get('reviewed_distinct_name_and_organization_addresses') is not True
                        or conflict.get('target_identifier')!=replay['final_result'].get('matched_registry_identifier')
                        or conflict.get('adverse_identifier')==replay['final_result'].get('matched_registry_identifier')
                        or len(conflict.get('source_files',[]))!=2):
                    raise ValueError('Independent identity-conflict review incomplete')
                for original in conflict['source_files']:
                    if hashlib.sha256(Path(original['path']).read_bytes()).hexdigest()!=original['sha256']:
                        raise ValueError('Original identity-conflict profile changed')
                for original in conflict.get('irs_originals',[]):
                    if hashlib.sha256(Path(original['source_file']).read_bytes()).hexdigest()!=original['source_file_sha256']:
                        raise ValueError('Original independent identity corpus changed')
                if {entry['row']['EIN'] for entry in conflict.get('irs_originals',[])}!={case['ein'],conflict['adverse_ein']}:
                    raise ValueError('Conflicting entity EIN provenance incomplete')
            recovery_path=directory/'READINESS-RECOVERY-REPLAY.json'
            if recovery_path.exists():
                recovery=json.loads(recovery_path.read_text(encoding='utf-8'))
                worker=recovery.get('worker',{})
                interval=recovery.get('observed_interval_ms',0)
                if (recovery.get('passed') is not True
                        or recovery.get('successful_bounded_readiness_recovery') is not True
                        or recovery.get('live_product_validation') is not False
                        or recovery.get('external_requests_sent')!=0
                        or recovery.get('query') not in replay['queries']
                        or recovery.get('runtime_sha256')!={name:hashes[name] for name in [
                            'deployment/staging_connector/registry-content.js','deployment/staging_connector/registry-worker.js']}
                        or worker.get('worker_source_sha256')!=hashes['deployment/staging_connector/registry-worker.js']
                        or worker.get('error') or worker.get('result',{}).get('ready') is not True
                        or not 0<interval<=worker.get('elapsed_ms',0)<45000):
                    raise ValueError('Original bounded readiness recovery proof incomplete')
                originals=recovery.get('source_files',[])
                if len(originals)!=2:raise ValueError('Recovery requires both original observations')
                for observed in originals:
                    if hashlib.sha256(Path(observed['path']).read_bytes()).hexdigest()!=observed['sha256']:
                        raise ValueError('Original recovery observation changed')
                first,after=[json.loads(Path(item['path']).read_text(encoding='utf-8')) for item in originals]
                from datetime import datetime
                observed_ms=lambda value:round(datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()*1000)
                if (first['source_url']!=after['source_url'] or first.get('main_html')
                        or not after.get('main_html')
                        or observed_ms(after['captured_at'])-observed_ms(first['captured_at'])!=interval):
                    raise ValueError('Recovery interval or original blocked/completed pages mismatch')
                conditions=list(dict.fromkeys(conditions+['source_blocks','automatic_recovery']))
                stages['recovery']={'outcome':'passed','note':recovery['condition_scope'],
                    'receipt':str(recovery_path),'sha256':hashlib.sha256(recovery_path.read_bytes()).hexdigest()}
            elif 'automatic_recovery' in conditions:
                raise ValueError('Recovery tag without original native-worker recovery proof')
            manifest['cases'].append({'state':'NC','organization_key':case['ein'],
                'organization_name':case['organization_name'],'source_conditions':conditions,
                'source':{'kind':'original_capture','input_mutations':[],'url':data['source_url'],
                    'observed_at':data['captured_at'],'path':str(source),'sha256':source_hash,
                    'receipt_path':str(receipt),'receipt_sha256':hashlib.sha256(receipt.read_bytes()).hexdigest()},
                'test':{'candidate_commit':candidate,'original_source_reviewed':True,'stages':stages,
                        'replay_receipt':str(directory/'LOCAL-REPLAY.json'),
                        'identity_limitation':'NC does not display the requested EIN. Record/source availability and local identity decisions do not independently establish EIN ownership.'}})
        except (OSError,KeyError,ValueError,StopIteration)as error:
            excluded.append({'case':str(directory),'reason':str(error)})
    result=evaluate(manifest);result['bundles_not_qualified']=excluded;result['candidate_runtime_sha256']=hashes
    (root/'GATE-MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (root/'GATE-RESULT.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'qualified':result['states']['NC']['qualified_organizations'],
                     'shortfall':result['states']['NC']['shortfall'],'gate_passed':result['passed'],
                     'missing_conditions':result['states']['NC']['missing_conditions'],
                     'condition_shortfalls':result['states']['NC']['condition_shortfalls'],
                     'bundles_not_qualified':excluded},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('root');args=parser.parse_args();refresh(args.root)
