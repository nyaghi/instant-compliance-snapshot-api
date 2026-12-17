"""Collect originals for already observed NC choices; never certify search coverage."""
import copy
import json
import secrets
import time
from deployment import nc_incomplete_review as review
from deployment import state_snapshots as ss

KEY = 'nc_partial_originals'


def _payload(flow):
    return dict(reason=review.REASON, query_id=flow['pending']['query_id'],
                nc_partial_candidates=flow['partial'])


def _context(master, record, flow):
    source = {**record, 'pending': flow['pending']}
    return review.from_failure(master, source, _payload(flow), context_only=True)


def _finish(master, record):
    flow = record[KEY]
    token = ss.REFERENCES.set(record.get('source_snapshots', []))
    try:
        context = review.from_failure(master, {**record, 'pending': flow['pending']},
                                      _payload(flow), context_only=True)
        if context is None:
            return 409, {'error': 'The North Carolina candidate scope changed or expired.'}
        data, choices = context
        saved = {r.get('identifier') for r in record.get('source_snapshots', [])}
        checks = []
        for row in choices['records']:
            observed = flow.get('profiles', {}).get(row['identifier'], {})
            checks.append({'identifier': row['identifier'], 'source_url': row['url'],
                'status': observed.get('status', 'not_read'),
                'reason': observed.get('reason', ''),
                'snapshot_available': row['identifier'] in saved})
        # These observations enter the existing signed review before it is
        # packed, so confirmation/rejection cannot lose their record binding.
        data['nc_incomplete_source']['profile_checks'] = checks
        master.attach_identity_review(data, choices)
        data = master.confirmation_result_for_public(data)
    finally:
        ss.REFERENCES.reset(token)
    data['nc_candidate_originals'] = {'schema': 1, 'attempted': flow.get('attempted', 0),
        'saved': len({r.get('identifier') for r in record.get('source_snapshots', [])
                      if r.get('identifier') in flow['identifiers']}),
        'search_complete': False}
    return 200, {'phase': 'complete', 'result': data}


def _next(master, record, context):
    flow = record[KEY]
    candidates = context[1]['records']
    if [r['identifier'] for r in candidates] != flow['identifiers']:
        return 409, {'error': 'The North Carolina candidate order changed.'}
    if flow['index'] >= len(candidates) or time.time() >= flow['deadline'] - 4:
        return _finish(master, record)
    row = candidates[flow['index']]
    query = dict(state='NC', operation='detail', identifier=row['identifier'],
                 url=row['url'], history='profile')
    record['pending'] = {'query_id': secrets.token_urlsafe(18), 'query': query}
    flow['attempted'] = flow.get('attempted', 0) + 1
    return 200, {'phase': 'search', **record['pending'],
        'check_token': master.ny_connector_pack(record),
        KEY: {'schema': 1, 'deadline': flow['deadline']},
        'lookup_remaining_ms': max(0, int((record['expires']-time.time())*1000)),
        'expires_in': max(0, int(record['expires']-time.time()))}


def begin(master, record, payload):
    if record.get('nc_partial_originals_protocol') is not True:
        return None
    context = review.from_failure(master, record, payload, context_only=True)
    if context is None:
        return None
    candidates = context[1]['records']
    # The small-choice path is bounded independently of the unchanged source
    # lifetime. Larger/late reviews retain their existing safe handoff.
    if (not 1 <= len(candidates) <= 3 or record['expires']-time.time() < 12
            or len(json.dumps(payload['nc_partial_candidates']).encode()) > 40000):
        return None
    record[KEY] = {'pending': copy.deepcopy(record['pending']),
        'partial': copy.deepcopy(payload['nc_partial_candidates']),
        'identifiers': [r['identifier'] for r in candidates], 'index': 0,
        'deadline': min(record['expires']-4, time.time()+30)}
    return _next(master, record, context)


def advance(master, record, payload, action):
    flow = record.get(KEY)
    pending = record.get('pending') or {}
    if (record.get('state') != 'NC' or record.get('mode') != 'standard'
            or not isinstance(flow, dict) or action not in {'advance', 'fail'}
            or payload.get('query_id') != pending.get('query_id')):
        return 409, {'error': 'The North Carolina original belongs to another command.'}
    context = _context(master, record, flow)
    if context is None:
        return 409, {'error': 'The North Carolina candidate scope changed or expired.'}
    candidates = context[1]['records']
    if (flow['index'] >= len(candidates)
            or [r['identifier'] for r in candidates] != flow['identifiers']):
        return 409, {'error': 'The North Carolina candidate scope changed.'}
    row = candidates[flow['index']]
    query = dict(state='NC', operation='detail', identifier=row['identifier'],
                 url=row['url'], history='profile')
    if pending.get('query') != query:
        return 409, {'error': 'The North Carolina profile command changed.'}
    if action == 'fail' or time.time() >= flow['deadline']:
        reason = ('time_limit' if time.time() >= flow['deadline'] else
                  'source_error' if payload.get('reason') == 'NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR'
                  else 'time_limit' if payload.get('reason') in
                    {'NY_CONNECTOR_TIMEOUT', 'NY_CONNECTOR_TAB_READY_TIMEOUT'} else 'unavailable')
        flow.setdefault('profiles', {})[row['identifier']] = {'status': 'unavailable', 'reason': reason}
        return _finish(master, record)
    try:
        evidence = master.final_four_clean_evidence(payload.get('evidence'), query)
        checked = master.nc_charity_profile_evidence(row, evidence['fields'])
        if (checked['identifier'] != row['identifier'] or checked['raw_status'] != row['raw_status']
                or checked.get('expiration') != row.get('expiration')
                or master.normalized_match_name(checked['name']) != master.normalized_match_name(row['name'])):
            raise ValueError('Profile differs from the observed choice')
    except (ValueError, TypeError, KeyError):
        return 409, {'error': 'The North Carolina original differs from the observed candidate.'}
    ss.connector_archive(record, payload, query, evidence)
    flow.setdefault('profiles', {})[row['identifier']] = {'status': 'read', 'reason': ''}
    flow['index'] += 1
    return _next(master, record, context)
