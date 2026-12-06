"""Final empty-page capture after the existing Alabama decision is settled."""
import copy
import secrets
import time
PROTOCOL='al-final-empty-v1'

def prepare(master,record,response):
    if (record.get('state') != 'AL' or response.get('phase') != 'complete'
            or record.get('al_evidence_protocol') != 'al-selected-capture-v1'):
        return response
    result = response['result']
    if result.get('evidence_url') or result.get('identity_review') or not record.get('completed'):
        return response
    from deployment.state_snapshots import key
    identifier = result.get('matched_registry_identifier')
    name = result.get('matched_registry_name')
    last = record['completed'][-1]
    evidence = last.get('evidence') or {}
    query = last['query']
    rows = evidence.get('rows') or []
    if (not identifier or not name or evidence.get('query') != query
            or query.get('operation') != 'search' or evidence.get('complete') is not True
            or evidence.get('verification_pending') is not False
            or len(rows) != evidence.get('total') or not any(
                len(row) >= 2 and row[1] == identifier and key(row[0]) == key(name) for row in rows)):
        return response
    result = {**result, 'al_evidence_audit': {'initial': record.get('al_archive_disposition', 'link_unavailable')}}
    remaining = int((record['expires'] - time.time()) * 1000)
    if remaining < 1500:
        return {**response, 'result': result}
    query_id = secrets.token_urlsafe(18)
    pending = {'query_id': query_id, 'query': query, 'result': result}
    try:
        token = master.ny_connector_pack({**record, 'al_selected_capture': pending})
    except ValueError:
        return {**response, 'result': result}
    return {'phase': 'capture_selected', 'result': result, 'query': query,
            'query_id': query_id, 'check_token': token, 'lookup_remaining_ms': remaining}


def complete_selected(record, payload):
    from deployment.state_snapshots import connector_archive, attach_links
    pending = record.get('al_selected_capture')
    if (record.get('state') != 'AL' or record.get('al_evidence_protocol') != 'al-selected-capture-v1'
            or not pending or pending['query_id'] != payload.get('query_id')
            or not record['completed'] or record['completed'][-1]['query'] != pending['query']):
        return 409, {'error': 'The capture does not belong to the selected Alabama record.'}
    result = pending['result']
    disposition = connector_archive(record, payload, pending['query'], record['completed'][-1]['evidence'])
    from deployment.state_snapshots import key
    refs = [r for r in record.get('source_snapshots', [])
            if r.get('identifier') == result['matched_registry_identifier']
            and key(r.get('record_name') or '') == key(result['matched_registry_name'])]
    result = attach_links(result, refs)
    audit = {**result['al_evidence_audit'], 'retry': disposition or 'unbound',
             'linked': bool(result.get('evidence_url'))}
    return 200, {'phase': 'complete', 'result': {**result, 'al_evidence_audit': audit}}


def complete(master,record,payload):
    from deployment.state_snapshots import connector_archive,attach_links
    from deployment.search_history import attach
    pending=record.get('al_final_empty')
    if (record.get('state')!='AL' or record.get('al_evidence_protocol')!=PROTOCOL
        or not isinstance(pending,dict) or payload.get('query_id')!=pending.get('query_id')
        or not record.get('completed') or record['completed'][-1].get('query')!=pending.get('query')):
        return 409,{'error':'The capture is stale or belongs to another registry query.'}
    last=record['completed'][-1]
    # Reuse only signed, previously cleaned evidence; ignore payload evidence/status.
    before=copy.deepcopy(record.get('source_snapshots',[]))
    connector_archive(record,payload,pending['query'],last['evidence'])
    if before==record.get('source_snapshots',[]):
        return 200,{'phase':'complete','result':copy.deepcopy(pending['result'])}
    result=attach_links(copy.deepcopy(pending['result']),record.get('source_snapshots',[]))
    return 200,{'phase':'complete','result':attach(record,result)}
