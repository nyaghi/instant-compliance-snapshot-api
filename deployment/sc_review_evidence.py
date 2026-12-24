"""Photograph the visible, source-bound SC choices within its existing allowance."""
import re
import time


def capture(master, result, run, deadline):
    rows = (result.get('_worker_identity_review') or {}).get('records', [])
    if (result.get('state') != 'SC' or run.state != 'SC'
            or result.get('reason_code') not in {'SC_SCOPE_CANDIDATE_REVIEW','SC_EXEMPT_OFFICE_IDENTITY_REVIEW'}
            or re.sub(r'\D', '', str(result.get('ein', ''))) != run.ein
            or not isinstance(rows, list) or not 1 <= len(rows) <= 100):
        return False
    from deployment.source_visual_adapters import capture_selected_sc_source
    stop = min(deadline, time.monotonic()+16)
    order = sorted(rows, key=lambda row: row.get('match', {}).get('score', 0), reverse=True)
    seen = set()
    for row in order[:3]:
        identifier = str(row.get('identifier', ''))
        if (identifier in seen or not re.fullmatch(r'P\d+', identifier)
                or row.get('url') != 'https://search.scsos.com/charities'
                or row.get('_identity_outcome') != 'possible'
                or row.get('ein') or not row.get('name')
                or row.get('status') not in {'Current','Upcoming Filing','Delinquent','Exempt',
                    'Suspended','Revoked','Closed / Withdrawn / Canceled'}):
            continue
        seen.add(identifier)
        if time.monotonic()+3 >= stop:
            break
        candidate = {**result, 'success': True, 'status': row['status'],
                     'matched_registry_name': row['name'], 'matched_registry_identifier': identifier}
        run.selected_visual_attempted = False
        capture_selected_sc_source(master, candidate, run, stop)
    run.selected_visual_attempted = True
    return True
