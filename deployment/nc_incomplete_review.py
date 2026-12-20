"""Offer query-bound NC cards for user confirmation without certifying coverage.

The source still failed its completeness check. Only a signed user identity
decision can apply the card's status or the requested conservative fallback.
"""
import json
import time

REASON = 'NY_CONNECTOR_REGISTRY_NC_RESULT_COUNT_MISMATCH'
CODE = 'NC_INCOMPLETE_CANDIDATE_REVIEW'
RESULTS = 'https://www.sosnc.gov/online_services/search/Charities_Results'
FIELDS = {'CSL Legal Name','CSL Type','Status','License','Expiration Date',
          'Extension End Date','profile_url','aliases','display_name'}


def policy_status(row):
    if row['raw_status'] == 'In-Process':
        return 'Pending', 'state_reported_in_process'
    status = row.get('status')
    if status in {'Exempt','Suspended','Revoked','Failed to Renew','Closed / Withdrawn / Canceled'}:
        return status, 'state_record'
    if status in {'Current','Upcoming Filing','Delinquent'} and row.get('expiration'):
        return status, 'state_record'
    return 'Delinquent', 'conservative_incomplete_filing_information'


def from_failure(master, record, payload, *, context_only=False):
    if not (master.trial_identity() or {}).get('permanent_staging'):
        return None
    pending = record.get('pending') or {}
    query = pending.get('query') or {}
    part = payload.get('nc_partial_candidates')
    if (record.get('state') != 'NC' or record.get('mode') != 'standard'
            or payload.get('reason') != REASON or not pending.get('query_id')
            or payload.get('query_id') != pending['query_id']
            or query.get('state') != 'NC' or query.get('operation') != 'search'
            or not isinstance(part, dict)
            or set(part) != {'schema','state','query','complete','verification_pending','displayed_total','rows','source_url'}
            or type(part.get('schema')) is not int or part.get('schema') != 1 or part.get('state') != 'NC'
            or part.get('query') != query or part.get('complete') is not False
            or part.get('verification_pending') is not False or part.get('source_url') != RESULTS
            or type(part.get('displayed_total')) is not int or not 0 <= part['displayed_total'] <= 100
            or not isinstance(part.get('rows'), list) or not 1 <= len(part['rows']) <= 100
            or len(json.dumps(part,ensure_ascii=False).encode()) > 160000
            or record.get('expires',0) <= time.time()):
        return None
    raw_rows = part['rows']
    if len(raw_rows) == part['displayed_total']:
        return None
    org = master.checker.Organization(record['organization_name'],record['ein'])
    targets = [record['organization_name'],*record.get('alternate_names',[])]
    excluded = set(record.get('identity_context',{}).get('rejected',[]))
    candidates=[];seen=set()
    try:
        for raw in raw_rows:
            if (not isinstance(raw,dict) or not set(raw).issubset(FIELDS)
                    or any(not isinstance(v,str) or len(v)>2000 for k,v in raw.items() if k!='aliases')):
                return None
            row = master.nc_charity_record_evidence(raw,search_card=True)
            if row['identifier'] in seen:
                return None
            seen.add(row['identifier'])
            if row.get('non_charity_scope') or row['identifier'] in excluded:
                continue
            decisions=[master.score_candidate(target,org.ein,{'name':name,'ein':row.get('ein','')})
                       for target in targets for name in [row['name'],*row.get('aliases',[])]]
            if not any(d.get('decision') in {'accepted','possible'} for d in decisions):
                continue
            status,basis=policy_status(row)
            row.update(status=status,_identity_outcome='possible',_nc_partial_basis=basis)
            candidates.append(row)
    except (ValueError,TypeError,KeyError):
        return None
    # The ordinary collector already reconciles legitimate grouped counts.
    # A coherent grouped result is not this incomplete-source handoff.
    grouped={r.get('License') or 'pending:'+r['CSL Legal Name'] for r in raw_rows}
    licensed={r['CSL Legal Name'] for r in raw_rows if r.get('License')}
    registration_groups={r.get('License') or 'pending:'+r['CSL Legal Name'] for r in raw_rows
                         if r.get('License') or r['CSL Legal Name'] not in licensed}
    if part['displayed_total'] in {len(grouped),len(registration_groups)} or not candidates:
        return None
    data=master.final_four_connector_failure(record,REASON)
    note=('North Carolina returned possible matches that need your confirmation. '
          'Confirm the record that belongs to your organization. In-Process is reported as Pending; '
          'insufficient filing information uses CharityClarity\'s conservative Delinquent default after confirmation.')
    data.update(status='Needs Review',success=False,reason_code=CODE,status_reason=CODE,
                comments=note,source_note=note,
                nc_incomplete_source={'schema':1,'reason':REASON,'search_complete':False,
                                      'displayed_total':part['displayed_total'],'returned_cards':len(raw_rows)})
    context={'records':candidates,'search_complete':False,'exclusive':True,
             'owner':[record['email'],record['device']]}
    if context_only:
        return data, context
    master.attach_identity_review(data,context)
    return master.confirmation_result_for_public(data) if (data.get('identity_review') or {}).get('candidates') else None


def apply_confirmation(data, record, accepted, note):
    if (data.get('state') != 'NC' or record['base'].get('reason_code') != CODE
            or record['base'].get('nc_incomplete_source',{}).get('schema') != 1
            or record.get('search_complete') is not False or len(accepted) != 1):
        raise ValueError('The incomplete North Carolina choice changed. Rerun this state.')
    chosen=accepted[0]
    status=chosen.get('interpreted_status')
    if status not in {'Pending','Delinquent','Current','Upcoming Filing','Exempt','Suspended','Revoked','Failed to Renew','Closed / Withdrawn / Canceled'}:
        raise ValueError('The selected North Carolina record has no supported interpretation.')
    fallback=(status=='Delinquent' and not chosen.get('expiration')
              and chosen.get('raw_status') not in {'Delinquent','Revoked','Suspended'})
    explanation=('The registry shows In-Process, so CharityClarity reports Pending.' if status=='Pending'
                 else 'Filing information is insufficient. CharityClarity applies its conservative Delinquent default; the state has not established an overdue filing.' if fallback
                 else f'CharityClarity reports {status} from the selected state record.')
    data.update(status=status,success=True,matched_registry_name=chosen['name'],
                matched_registry_identifier=chosen['identifier'],source_url=chosen['url'],
                raw_status_text=chosen['raw_status'],computed_due_date=chosen.get('expiration',''),
                classification_basis='conservative_incomplete_filing_information' if fallback else 'user_confirmed_state_record',
                comments=note+explanation+' Not all North Carolina results could be verified. This status uses the record you confirmed.')
    return data
