"""Re-establish a selected NC profile in a replacement source session.

Signed master replay retains earlier evidence, but cannot transfer the source
worker's search ownership. Reacquire the original complete search once before
optional history needs a profile from the former session. Keep the URL guard.
"""

class SessionBindingError(Exception):
    """A new source search disagrees with the previously selected profile."""


def mark_fresh_session(record):
    record['nc_transport_boundary'] = len(record.get('completed', []))


def search_before_history(master, record, query):
    boundary = record.get('nc_transport_boundary')
    completed = record.get('completed', [])
    if (record.get('state') != 'NC' or record.get('nc_selected_history') is not True
            or query.get('operation') != 'detail' or query.get('history') != 'selected'
            or type(boundary) is not int or not 0 <= boundary <= len(completed)):
        return None
    identifier, url = query.get('identifier'), query.get('url')
    # Only a validated profile in this signed lookup may initiate reacquisition.
    if not any(item['query'].get('operation') == 'detail'
               and item['query'].get('identifier') == identifier
               and item['query'].get('url') == url
               and item['evidence'].get('fields', {}).get('Registration #') == identifier
               and item['evidence'].get('fields', {}).get('profile_url') == url
               for item in completed[:boundary]):
        return None
    searches = []
    for index, item in enumerate(completed):
        q, evidence = item['query'], item['evidence']
        if q.get('operation') != 'search' or evidence.get('complete') is not True:
            continue
        master.final_four_search_evidence(evidence, 'NC', q)
        matching = [r for r in evidence.get('rows', []) if r.get('License') == identifier]
        if index >= boundary and matching:
            if len(matching) == 1 and matching[0].get('profile_url') == url:
                return None
            raise SessionBindingError('North Carolina selected profile changed after session recovery')
        searches.append((index, q, matching))
    original = next((q for index, q, matches in reversed(searches)
                     if index < boundary and len(matches) == 1
                     and matches[0].get('profile_url') == url), None)
    if original is None:
        raise SessionBindingError('North Carolina selected profile has no original search binding')
    if any(index >= boundary and q == original for index, q, _ in searches):
        raise SessionBindingError('North Carolina selected profile missing after session recovery')
    return dict(original)
