"""One automatic NC cooldown resumes only the signed unfinished query.

Thirty seconds is a bounded product backoff, not a claim about NC's limit.
No new deadline, query plan, identity, cookie, source or accepted evidence.
"""
import secrets

REASON = 'NY_CONNECTOR_NC_RATE_LIMITED'
PAUSE_MS = 30000


def authorize(master, record, payload, now):
    if not (master.trial_identity() or {}).get('permanent_staging'):
        return None
    pending = record.get('pending') or {}
    query = pending.get('query') or {}
    if (record.get('state') != 'NC' or record.get('mode') != 'standard'
            or record.get('recovery_protocol') != 'nc-fresh-search-v1'
            or payload.get('reason') != REASON
            or record.get('nc_search_recovery') or record.get('nc_specific_name_recovery')
            or record.get('nc_rate_limit_recovery')
            or not pending.get('query_id') or payload.get('query_id') != pending['query_id']
            or query.get('state') != 'NC' or query.get('operation') != 'search'
            or record.get('expires', now) - now <= 90):
        return None
    record['nc_search_recovery'] = {'attempt': 1, 'reason': REASON}
    record['nc_rate_limit_recovery'] = {'attempt': 1, 'pause_ms': PAUSE_MS}
    from deployment.nc_history_rebind import mark_fresh_session
    mark_fresh_session(record)
    pending['query_id'] = secrets.token_urlsafe(18)
    pending['history_issued_at'] = now
    remaining = max(0, int((record['expires'] - now) * 1000))
    return dict(phase='search', **pending,
                recovery={'action': 'fresh_browser', 'attempt': 1,
                          'reason': REASON, 'pause_ms': PAUSE_MS},
                check_token=master.ny_connector_pack(record),
                lookup_remaining_ms=remaining, expires_in=remaining // 1000)


def mark_exhausted(data, record, reason):
    if (record.get('state') == 'NC' and reason == REASON
            and record.get('nc_rate_limit_recovery', {}).get('attempt') == 1):
        data['nc_automatic_recovery'] = {
            'schema': 1, 'reason': REASON, 'attempts': 1, 'exhausted': True}
    return data
