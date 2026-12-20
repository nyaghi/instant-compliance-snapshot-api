"""Fail-closed evidence accounting. Unit/model volume never supplies source cases."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

MINIMUM_ORGANIZATIONS = 100
REQUIRED_STAGES = {'acquisition','parsing','identity','selection','status_dates','evidence','signed_confirmation','recovery'}
MANDATORY_STAGES = REQUIRED_STAGES - {'signed_confirmation','recovery'}


def evaluate(manifest):
    roots=[Path(p).resolve() for p in manifest['evidence_roots']]
    states=manifest['affected_states'];commit=manifest['candidate_commit']
    if not states or len(states)!=len(set(states)) or not commit:
        raise ValueError('affected states and candidate must be explicit')
    for state in states:
        if not manifest.get('required_source_conditions',{}).get(state):
            raise ValueError('required source-condition coverage must be explicit for '+state)
    minimum_examples=manifest.get('minimum_condition_examples',1)
    if type(minimum_examples) is not int or minimum_examples<1:
        raise ValueError('source-condition minimum must be a positive integer')
    results={state:{'qualified_organizations':0,'qualified_keys':[],'excluded':[],
                    'covered_conditions':[],'condition_counts':{},'missing_conditions':[]} for state in states}
    csv_cache={}
    def read(relative,expected):
        path=Path(relative).resolve()
        if not any(path.is_relative_to(root) for root in roots):raise ValueError('outside evidence roots')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise ValueError('source integrity mismatch')
        return path,data
    for case in manifest.get('cases',[]):
        state=case.get('state');key=case.get('organization_key','')
        if state not in results:raise ValueError('unexpected state')
        try:
            if not key or not case.get('organization_name'):raise ValueError('organization identity missing')
            source=case['source'];test=case['test']
            if source.get('kind') not in {'original_capture','official_dataset_row'}:
                raise ValueError('supplemental or unproven source; not an independent case')
            if source.get('input_mutations')!=[]:raise ValueError('source inputs mutated or not audited')
            parsed=urlparse(source['url'])
            if parsed.scheme!='https' or parsed.hostname not in manifest['official_domains'][state]:
                raise ValueError('unverified source origin')
            if not source.get('observed_at'):raise ValueError('source observation date missing')
            path,data=read(source['path'],source['sha256'])
            if source['kind']=='original_capture':
                _,receipt=read(source['receipt_path'],source['receipt_sha256'])
                receipt=json.loads(receipt)
                if (receipt.get('organization_key')!=key or receipt.get('state')!=state
                        or receipt.get('source_sha256')!=source['sha256']
                        or receipt.get('capture_method')!='browser_registry_read'
                        or receipt.get('synthetic') is not False):
                    raise ValueError('capture receipt is not independently bound to this organization')
            else:
                cache_key=(str(path),source['sha256'],source['row_id_field'])
                if cache_key not in csv_cache:
                    rows=list(csv.DictReader(data.decode('utf-8-sig').splitlines()))
                    ids=[r[source['row_id_field']]for r in rows]
                    if len(ids)!=len(set(ids)):raise ValueError('dataset row identifiers not unique')
                    csv_cache[cache_key]=dict(zip(ids,rows))
                row=csv_cache[cache_key][source['row_id']]
                if row[source['organization_id_field']]!=source['organization_id_value']:
                    raise ValueError('dataset row organization binding mismatch')
                if source['organization_id_value']!=key:raise ValueError('dataset organization differs from case')
                expected=hashlib.sha256(json.dumps(row,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                if expected!=source['row_sha256']:raise ValueError('record values differ from original dataset row')
            if test.get('candidate_commit')!=commit:raise ValueError('case tested on different candidate')
            if test.get('original_source_reviewed') is not True:raise ValueError('source facts not reviewed')
            stages=test.get('stages',{})
            for stage in REQUIRED_STAGES:
                item=stages.get(stage,{})
                if stage not in MANDATORY_STAGES and item.get('outcome')=='not_applicable' and item.get('reason'):continue
                if item.get('outcome')!='passed':raise ValueError('required stage incomplete: '+stage)
            result=results[state]
            if key in result['qualified_keys']:raise ValueError('same organization already counted for state')
            result['qualified_keys'].append(key)
            result['covered_conditions']=sorted(set(result['covered_conditions'])|set(case.get('source_conditions',[])))
            for condition in set(case.get('source_conditions',[])):
                result['condition_counts'][condition]=result['condition_counts'].get(condition,0)+1
        except (KeyError,ValueError,OSError,TypeError,UnicodeError) as error:
            results[state]['excluded'].append({'organization_key':key,'reason':str(error)})
    for state,result in results.items():
        result['qualified_organizations']=len(result['qualified_keys'])
        result['shortfall']=max(0,MINIMUM_ORGANIZATIONS-result['qualified_organizations'])
        required=manifest.get('required_source_conditions',{}).get(state,[])
        result['missing_conditions']=sorted(set(required)-set(result['covered_conditions']))
        result['condition_shortfalls']={condition:minimum_examples-result['condition_counts'].get(condition,0)
            for condition in required if result['condition_counts'].get(condition,0)<minimum_examples}
        result['passed']=not result['shortfall'] and not result['condition_shortfalls']
    return {'passed':all(r['passed']for r in results.values()),'minimum_per_state':MINIMUM_ORGANIZATIONS,
            'minimum_condition_examples':minimum_examples,
            'candidate_commit':commit,'states':results,'synthetic_inputs_counted':0}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('manifest');parser.add_argument('--output',required=True)
    args=parser.parse_args();result=evaluate(json.loads(Path(args.manifest).read_text(encoding='utf-8')))
    Path(args.output).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({s:{k:v for k,v in r.items()if k not in{'qualified_keys','excluded'}}for s,r in result['states'].items()},indent=2))
    raise SystemExit(0 if result['passed']else 1)
