"""DC BOSS discovery contracts; interpretation stays with the existing master.

Only ordinary browser searches supply these public fields. No account tokens,
cookies, API authentication, corporate standing, or GIS fallback is interpreted.
"""
import base64
import copy
import json
import math
import re
import time
import uuid
import zlib
from datetime import date, datetime

from deployment.dc_boss_evidence import LABELS, norm

SEARCH = 'https://boss.dc.gov/business/business-license-search'
PUBLIC_SEARCH = 'https://boss.dc.gov/homepage/business-license-search'
DETAILS = {'https://boss.dc.gov/licensing/license-details',
           'https://boss.dc.gov/homepage/license-details'}
KIND = 'dc-boss-discovery-v1'
ACTIVITIES = {'Charitable Solicitation', 'Charitable Exempt'}
MAX_TERMS = 40
MAX_SEARCH_ROWS = 5000  # Complete, browser-verified paginated licensing grids.
MAX_DETAILS = 100
INSPECTION_BATCH_SIZE = 20  # Existing connector request bound; one lookup deadline.
LOOKUP_SECONDS = 90
TOKEN_SECONDS = 120  # Bounded identity interpretation/archive acknowledgement; no fresh source work.
CLOCK_SKEW_SECONDS = 5  # Same cross-host allowance already used by the owned BOSS request validator.
MAX_RECEIPT_BYTES = 4_000_000  # Validated source history; bounded before and after decompression.


def compact_receipts(receipts):
    """Keep complete validated history without enlarging the signed-token bound."""
    raw = json.dumps(receipts,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf8')
    if len(raw) > MAX_RECEIPT_BYTES:
        raise ValueError('DC source history exceeds bounded continuation')
    if len(raw) <= 50000:
        return receipts
    return dict(encoding='zlib-json-v1',size=len(raw),content=base64.b64encode(zlib.compress(raw,9)).decode('ascii'))


def retained_receipts(scope):
    value = scope['receipts']
    if isinstance(value,list):
        return value
    if (not isinstance(value,dict) or set(value) != {'encoding','size','content'}
            or value['encoding'] != 'zlib-json-v1' or type(value['size']) is not int
            or not 1 <= value['size'] <= MAX_RECEIPT_BYTES
            or not isinstance(value['content'],str) or len(value['content']) > 250000):
        raise ValueError('DC source history continuation changed')
    try:
        decoder=zlib.decompressobj()
        raw=decoder.decompress(base64.b64decode(value['content'],validate=True),MAX_RECEIPT_BYTES+1)
        if (len(raw) != value['size'] or len(raw) > MAX_RECEIPT_BYTES or not decoder.eof
                or decoder.unused_data or decoder.unconsumed_tail):
            raise ValueError('DC source history continuation changed')
        receipts=json.loads(raw)
        if not isinstance(receipts,list) or not 1 <= len(receipts) <= MAX_TERMS:
            raise ValueError('DC source history continuation changed')
        return receipts
    except (ValueError,TypeError,zlib.error) as exc:
        raise ValueError('DC source history continuation changed') from exc


def validation_code(error):
    # Fixed validator messages only; never return payloads, tokens or credentials.
    codes = {
        'DC license detail differs from its search row': 'DC_DETAIL_ROW_MISMATCH',
        'DC license period changed during inspection': 'DC_DETAIL_PERIOD_CHANGED',
        'DC license fields incomplete': 'DC_DETAIL_FIELDS_INCOMPLETE',
        'DC license labels ambiguous': 'DC_DETAIL_LABELS_AMBIGUOUS',
        'DC required details incomplete': 'DC_REQUIRED_DETAILS_INCOMPLETE',
        'DC detail observation outside lookup': 'DC_DETAIL_OUTSIDE_LOOKUP',
        'DC required searches incomplete': 'DC_REQUIRED_SEARCHES_INCOMPLETE',
        'DC returned too many charitable licenses for complete inspection': 'DC_INSPECTION_LIMIT',
        'DC discovery scope expired or changed': 'DC_SCOPE_EXPIRED_OR_CHANGED',
    }
    return codes.get(str(error), 'DC_EVIDENCE_VALIDATION_FAILED')


def same_request(actual, expected):
    return isinstance(actual,dict) and json.dumps(actual,sort_keys=True,separators=(',',':'),allow_nan=False)==json.dumps(expected,sort_keys=True,separators=(',',':'),allow_nan=False)


def checked_scope(scope):
    if (not isinstance(scope, dict) or scope.get('kind') != KIND
            or not re.fullmatch(r'[a-f0-9]{32}', str(scope.get('id', '')))
            or not re.fullmatch(r'\d{9}', str(scope.get('ein', '')))
            or scope['ein'] == '000000000'
            or not isinstance(scope.get('name'), str) or not 1 <= len(scope['name']) <= 300
            or not isinstance(scope.get('terms'), list) or not 1 <= len(scope['terms']) <= MAX_TERMS
            or any(not isinstance(s, str) or not 1 <= len(s.strip()) <= 300 for s in scope['terms'])
            or len(set(scope['terms'])) != len(scope['terms'])
            or any(type(scope.get(k)) not in (int, float) or not math.isfinite(scope[k])
                   for k in ('issued', 'expires', 'source_expires'))
            or not scope['issued'] <= time.time() < scope['expires'] <= scope['issued'] + TOKEN_SECONDS
            or not scope['issued'] < scope['source_expires'] <= scope['issued'] + LOOKUP_SECONDS
            or scope['source_expires'] > scope['expires']):
        raise ValueError('DC discovery scope expired or changed')
    return scope


def request(scope, operation, **extra):
    checked_scope(scope)
    return dict(state='DC', operation=operation, discovery_schema=1,
                ein=scope['ein'], name=scope['name'], run_id=scope['id'],
                url=SEARCH, issued_at=scope['issued'], expires_at=scope['source_expires'], **extra)


def start(master, payload, owner):
    name, ein = payload.get('organization_name'), payload.get('ein')
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 300
            or not isinstance(ein, str) or not re.fullmatch(r'\d{2}-?\d{7}', ein)
            or ein.replace('-', '') == '000000000'):
        raise ValueError('An organization name and nine-digit EIN are required')
    ein = ein.replace('-', '')
    aliases = master.normalize_reviewed_names(payload.get('alternate_names', []), ein)
    context = master.REVIEWED_NAME_CONTEXT.set({ein: tuple(aliases)})
    try:
        required, generated = master.licensed_charity_names(master.checker.Organization(name.strip(), ein))
    finally:
        master.REVIEWED_NAME_CONTEXT.reset(context)
    # Keep every required literal, including reviewed one-word names. Generated
    # one-word fragments turn BOSS Contains into unrelated, unbounded searches.
    # No successful primary row discards the remaining reviewed-name searches.
    terms = list(dict.fromkeys([*required, *[term for term in generated if len(re.findall(r'\w+', term)) > 1]]))
    original_terms = terms
    terms, coverage = master.dc_boss_contains_plan(original_terms, reviewed_names=required)
    now = time.time()
    scope = checked_scope(dict(kind=KIND, id=uuid.uuid4().hex, owner=owner,
        ein=ein, name=name.strip(), alternate_names=aliases, terms=terms,
        original_terms=original_terms, contains_coverage=coverage,
        issued=now, source_expires=now+LOOKUP_SECONDS, expires=now+TOKEN_SECONDS, version=master.APP_VERSION))
    return dict(token=master.identity_review_pack(scope),
                request=request(scope, 'discover', terms=terms))


def source_date(value, *, optional=False):
    if optional and value in (None, '', 'N/A'):
        return None
    if not isinstance(value, str):
        raise ValueError('DC source date missing')
    if re.fullmatch(r'\d{4}-\d\d-\d\dT00:00:00', value):
        return date.fromisoformat(value[:10])
    if re.fullmatch(r'\d\d/\d\d/\d{4}', value):
        return datetime.strptime(value, '%m/%d/%Y').date()
    raise ValueError('DC source date invalid')


def search_row(raw):
    if not isinstance(raw, dict):
        raise ValueError('DC search row missing')
    keys = {'licenseId', 'licenseNumber', 'licenseeName', 'licenseActivity',
            'licenseMultipleActivties', 'effectiveDate', 'licenseEndDate', 'licenseeAddress'}
    if set(raw) != keys:
        raise ValueError('Unexpected DC search fields')
    if (not re.fullmatch(r'[a-fA-F0-9-]{36}', str(raw['licenseId']))
            or not (re.fullmatch(r'\d{1,16}', str(raw['licenseNumber']))
                    or isinstance(raw['licenseNumber'], str) and 5 <= len(raw['licenseNumber']) <= 32
                    and re.search(r'[A-Z]', raw['licenseNumber']) and re.search(r'\d', raw['licenseNumber'])
                    and re.fullmatch(r'[A-Z0-9]+(?:-[A-Z0-9]+)*', raw['licenseNumber']))
            or not isinstance(raw['licenseeName'], str) or not 1 <= len(raw['licenseeName'].strip()) <= 300
            or not isinstance(raw['licenseActivity'], str) or not 1 <= len(raw['licenseActivity']) <= 200):
        raise ValueError('DC search identity invalid')
    # Short legacy housing permits remain in grid accounting. Charity numbers
    # keep the stricter bound below, including secondary charity activities.
    # Unknown secondary-activity schemas cannot establish absence of a charity license.
    multiple = raw['licenseMultipleActivties']
    if multiple not in (None, ''):
        if (not isinstance(multiple, list) or len(multiple) > 20
                or any(not isinstance(v, str) or not 1 <= len(v) <= 200 for v in multiple)):
            raise ValueError('DC secondary activities require source inspection')
    activities = [raw['licenseActivity'], *(multiple or [])]
    # Issued legacy charitable licenses can have four digits. The UUID, full
    # row and ordinary exact-number detail must still agree before use.
    if ACTIVITIES.intersection(activities) and not re.fullmatch(r'\d{4,16}', str(raw['licenseNumber'])):
        raise ValueError('DC charity license number invalid')
    address = raw['licenseeAddress']
    if not isinstance(address, dict) or set(address) != {'streetAddress1','streetAddress2','city','state','zip5','country','fullAddress'}:
        raise ValueError('DC organization address schema changed')
    if any(v is not None and (not isinstance(v, str) or len(v) > 1000) for v in address.values()):
        raise ValueError('DC organization address invalid')
    source_date(raw['licenseEndDate'], optional=True)
    source_date(raw['effectiveDate'], optional=True)
    return dict(raw, charity=bool(ACTIVITIES.intersection(activities)))


def checked_cache_recovery(receipt):
    """Complete public grid followed by bound, full exact-number responses."""
    proof = receipt.get('cache_recovery')
    if proof is None:
        return None
    if (not isinstance(proof, dict) or set(proof) != {'kind','before','after','enumerated_at','enumerated','licenses'}
            or proof['kind'] != 'rendered-grid-exact-licenses-v1' or not 0 <= receipt['count'] <= 20):
        raise ValueError('DC cache recovery incomplete')
    keys = {'Business Results','Licensing Results'}
    before, after = proof['before'], proof['after']
    if (not isinstance(before, dict) or set(before) != keys
            or any(v is not None and (type(v) is not int or v < 0) for v in before.values())
            or not isinstance(after, dict) or set(after) != keys
            or any(type(v) is not int or v < 0 for v in after.values())
            or after['Licensing Results'] != receipt['count'] or before == after
            or type(proof['enumerated_at']) not in (int,float)
            or not receipt['submitted_at'] <= proof['enumerated_at'] <= receipt['completed_at']):
        raise ValueError('DC cache recovery grid changed')
    expected = [dict(identifier=row['licenseNumber'],name=row['licenseeName']) for row in receipt['rows']]
    if (proof['enumerated'] != expected or not isinstance(proof['licenses'], list)
            or len(proof['licenses']) != len(expected)):
        raise ValueError('DC cache recovery licenses incomplete')
    previous = proof['enumerated_at']
    for ref, item in zip(expected,proof['licenses']):
        if (not isinstance(item, dict) or set(item) != {'identifier','name','http_status','comparison','search_type','count','submitted_at','completed_at'}
                or any(item.get(k) != v for k,v in ref.items())
                or item['http_status'] != 200 or item['comparison'] != 'Exact Match'
                or item['search_type'] != 'License Number' or type(item['count']) is not int or item['count'] != 1
                or any(type(item[k]) not in (int,float) for k in ('submitted_at','completed_at'))
                or not previous <= item['submitted_at'] <= item['completed_at'] <= receipt['completed_at']):
            raise ValueError('DC cache recovery license changed')
        previous = item['completed_at']
    return proof


def checked_alias_narrowing(scope, term, receipt):
    """An unenumerated broad alias is never a completed negative search."""
    proof = receipt.get('narrowing')
    if proof is None:
        if receipt.get('comparison') != 'Contains':
            raise ValueError('DC query comparison changed')
        return None
    if (not re.fullmatch(r'[A-Za-z]{2,3}', term)
            or not any(len(re.findall(r'[A-Za-z]{4,}', name)) >= 2 for name in scope['terms'])
            or receipt.get('comparison') != 'Exact Match'
            or receipt.get('cache_recovery') is not None
            or not isinstance(proof, dict)
            or set(proof) != {'kind', 'comparison', 'http_status', 'counts', 'submitted_at', 'completed_at'}
            or proof['kind'] != 'overbroad-short-alias-exact-v1'
            or proof['comparison'] != 'Contains' or proof['http_status'] != 200):
        raise ValueError('DC short-name narrowing is not bound to its source')
    counts = proof['counts']
    if (not isinstance(counts, dict) or set(counts) != {'Business Results', 'Licensing Results'}
            or any(type(value) is not int or not 0 <= value <= 1_000_000 for value in counts.values())
            or counts['Licensing Results'] <= MAX_SEARCH_ROWS
            or any(type(proof[key]) not in (int, float) or not math.isfinite(proof[key])
                   for key in ('submitted_at', 'completed_at'))
            or not scope['issued'] - CLOCK_SKEW_SECONDS <= proof['submitted_at']
                <= proof['completed_at'] <= receipt['submitted_at']):
        raise ValueError('DC short-name narrowing is not bound to its source')
    return proof


def searches(scope, outcome, *, master=None):
    checked_scope(scope)
    expected = request(scope, 'discover', terms=scope['terms'])
    if (not isinstance(outcome, dict) or outcome.get('ok') is not True
            or not same_request(outcome.get('request'),expected) or not isinstance(outcome.get('receipts'), list)
            or len(outcome['receipts']) != len(scope['terms'])):
        raise ValueError('DC required searches incomplete')
    union, receipts = {}, []
    for term, receipt in zip(scope['terms'], outcome['receipts']):
        if (not isinstance(receipt, dict) or receipt.get('term') != term
                or receipt.get('url') not in {SEARCH, PUBLIC_SEARCH}
                or receipt.get('search_type') != 'Business Name'
                or receipt.get('complete') is not True or receipt.get('http_status') != 200
                or type(receipt.get('count')) is not int or not 0 <= receipt['count'] <= MAX_SEARCH_ROWS
                or not isinstance(receipt.get('rows'), list) or len(receipt['rows']) != receipt['count']
                or type(receipt.get('submitted_at')) not in (int, float)
                or type(receipt.get('completed_at')) not in (int, float)
                or not scope['issued']-CLOCK_SKEW_SECONDS <= receipt['submitted_at'] <= receipt['completed_at'] <= min(time.time()+CLOCK_SKEW_SECONDS, scope['source_expires'])):
            raise ValueError('DC result count or query binding changed')
        narrowing = checked_alias_narrowing(scope, term, receipt)
        seen, rows = set(), []
        for raw in receipt['rows']:
            row = search_row(raw)
            key = row['licenseNumber']
            if key in seen or key in union and union[key] != row:
                raise ValueError('DC duplicated or changed a license')
            seen.add(key); union[key] = row
            rows.append(dict(name=row['licenseeName'], identifier=key,
                             licenseCategory=row['licenseActivity'], expiration=row['licenseEndDate'] or ''))
        recovery = checked_cache_recovery(receipt)
        receipts.append(dict(term=term, rows=rows, submitted_at=receipt['submitted_at'],
                             completed_at=receipt['completed_at'], **({'cache_recovery': recovery} if recovery else {}),
                             **({'comparison': 'Exact Match', 'narrowing': narrowing} if narrowing else {})))
    targets = [row for row in union.values() if row['charity']]
    if master is not None:
        context = master.REVIEWED_NAME_CONTEXT.set({scope['ein']: tuple(scope['alternate_names'])})
        try:
            targets = master.dc_boss_inspection_candidates(
                master.checker.Organization(scope['name'], scope['ein']), targets)
        finally:
            master.REVIEWED_NAME_CONTEXT.reset(context)
    if len(targets) > MAX_DETAILS:
        raise ValueError('DC returned too many charitable licenses for complete inspection')
    return receipts, targets


def prepare_details(master, scope, outcome, *, store=None):
    receipts, targets = searches(scope, outcome, master=master)
    scope = {**scope, 'receipts':compact_receipts(receipts), 'targets':targets}
    if not targets:
        return dict(phase='complete', result=interpret(master, scope, [], store=store))
    requests = inspection_requests(scope)
    return dict(phase='inspect', token=master.identity_review_pack(scope),
                **({'request': requests[0]} if len(requests) == 1 else {'requests': requests}))


def inspection_requests(scope):
    targets = scope.get('targets')
    if not isinstance(targets, list) or not 1 <= len(targets) <= MAX_DETAILS:
        raise ValueError('DC inspected scope missing')
    return [request(scope, 'inspect', targets=[dict(identifier=r['licenseNumber'],
                name=r['licenseeName'], license_id=r['licenseId']) for r in targets[i:i+INSPECTION_BATCH_SIZE]])
            for i in range(0, len(targets), INSPECTION_BATCH_SIZE)]


def address_format(value):
    # Display formatting only: retain every address component and its case.
    return re.sub(r'\s*,\s*', ',', re.sub(r'\s+', ' ', value).strip()).rstrip(',')


def same_source_address(left, right):
    """Permit ZIP+4 precision in just one US source view; retain conflicts."""
    left, right = address_format(left), address_format(right)
    if left == right:
        return True
    pattern = r'(.+,)(\d{5})(?:\s*-\s*(\d{4}))?(,USA)'
    a, b = re.fullmatch(pattern, left), re.fullmatch(pattern, right)
    return bool(a and b and a[1] == b[1] and a[2] == b[2] and a[4] == b[4]
                and (a[3] == b[3] or bool(a[3]) != bool(b[3])))


def detail_fields(row, payload):
    if (not isinstance(payload, dict) or payload.get('url') not in DETAILS
            or not isinstance(payload.get('public_text'), str) or not 1 <= len(payload['public_text']) <= 20000):
        raise ValueError('DC original detail missing')
    text = payload['public_text']
    if re.search(r'user validation required|verify you are human|access denied|recaptcha', text, re.I):
        raise ValueError('DC source verification required')
    end = 'Licensee Information' if 'Licensee Information' in text else 'Registered/Resident Agent Information'
    if text.count('License Information') != 1 or text.count(end) != 1:
        raise ValueError('DC license fields incomplete')
    lines = [v.strip() for v in text.split('License Information')[1].split(end)[0].splitlines() if v.strip()]
    if any(lines.count(label) != 1 for label in LABELS):
        raise ValueError('DC license labels ambiguous')
    positions = [lines.index(label) for label in LABELS]
    if positions != sorted(positions):
        raise ValueError('DC license fields reordered')
    fields = {label:' '.join(lines[positions[i]+1:positions[i+1] if i+1<len(positions) else len(lines)]) for i,label in enumerate(LABELS)}
    if end != 'Licensee Information' and not (fields['Licensee'] == row['licenseeName'] == 'N/A'
            and fields['Trade Name'] not in {'','N/A'}):
        raise ValueError('DC licensee section absent')
    if (fields['License Number'] != row['licenseNumber']
            or norm(fields['Licensee']) != norm(row['licenseeName'])
            or fields['License Activity'] not in ACTIVITIES
            or fields['License Category'].casefold() != 'charitable services'
            or not fields['License Status'] or fields['License Status'] == 'N/A'
            or not same_source_address(fields['Premise Address'], row['licenseeAddress']['fullAddress'] or 'N/A')):
        raise ValueError('DC license detail differs from its search row')
    expires = source_date(fields['Expiration Date'], optional=True)
    if expires != source_date(row['licenseEndDate'], optional=True):
        raise ValueError('DC license period changed during inspection')
    if expires is None and fields['License Status'].casefold() not in {'cancelled','canceled','closed','withdrawn','revoked','expired'}:
        raise ValueError('DC license expiration not established')
    source_date(fields['Issue Date'])
    return fields


def completed_details(scope, outcome):
    checked_scope(scope)
    targets = scope.get('targets')
    if not isinstance(targets, list) or not 1 <= len(targets) <= MAX_DETAILS:
        raise ValueError('DC inspected scope missing')
    if len(targets) > INSPECTION_BATCH_SIZE:
        if (not isinstance(outcome, dict) or set(outcome) != {'inspection_batches'}
                or not isinstance(outcome['inspection_batches'], list)
                or len(outcome['inspection_batches']) != len(inspection_requests(scope))):
            raise ValueError('DC required details incomplete')
        rows = []
        for i, batch in enumerate(outcome['inspection_batches']):
            chunk = targets[i*INSPECTION_BATCH_SIZE:(i+1)*INSPECTION_BATCH_SIZE]
            rows.extend(completed_details({**scope, 'targets': chunk}, batch))
        return rows
    expected = request(scope, 'inspect', targets=[dict(identifier=r['licenseNumber'],name=r['licenseeName'],license_id=r['licenseId']) for r in targets])
    if (not isinstance(outcome, dict) or outcome.get('ok') is not True or not same_request(outcome.get('request'),expected)
            or not isinstance(outcome.get('details'), list) or len(outcome['details']) != len(targets)):
        raise ValueError('DC required details incomplete')
    rows = []
    for row, payload in zip(targets, outcome['details']):
        fields = detail_fields(row, payload)
        stamp = payload.get('observed_at')
        if type(stamp) not in (int,float) or not scope['issued']-CLOCK_SKEW_SECONDS <= stamp <= min(time.time()+CLOCK_SKEW_SECONDS,scope['source_expires']):
            raise ValueError('DC detail observation outside lookup')
        rows.append((row, fields))
    return rows


def finish_inspection(master, scope, outcome, *, store=None):
    """All signed chunks must complete before any registration interpretation."""
    if len(scope['targets']) > INSPECTION_BATCH_SIZE:
        batches = outcome.get('inspection_batches') if isinstance(outcome, dict) else None
        if (not isinstance(batches, list) or set(outcome) != {'inspection_batches'}
                or not 1 <= len(batches) <= len(inspection_requests(scope))):
            raise ValueError('DC required details incomplete')
        for i, batch in enumerate(batches):
            chunk = {**scope, 'targets': scope['targets'][i*INSPECTION_BATCH_SIZE:(i+1)*INSPECTION_BATCH_SIZE]}
            if isinstance(batch, dict) and batch.get('ok') is False:
                if i != len(batches)-1:
                    raise ValueError('DC required details incomplete')
                return dict(phase='complete', result=unavailable(chunk, batch, store=store))
            completed_details(chunk, batch)
        return finish(master, scope, outcome, store=store)
    return (dict(phase='complete', result=unavailable(scope, outcome, store=store))
            if isinstance(outcome, dict) and outcome.get('ok') is False
            else finish(master, scope, outcome, store=store))


def attach_receipts(scope, result, *, store=None, refs=()):
    from deployment import search_history
    record = dict(state='DC', purpose='registration', organization_name=scope['name'],
        ein=scope['ein'], issued=scope['issued'], alternate_names=scope['alternate_names'],
        source_archive_run_id=scope['id'], completed=[], source_snapshots=list(refs))
    for i, receipt in enumerate(retained_receipts(scope)):
        comparison = receipt.get('comparison', 'Contains')
        filter_label = f'Business Name; {comparison}; Licensing Results'
        if receipt.get('narrowing'):
            count = receipt['narrowing']['counts']['Licensing Results']
            filter_label += f'; the earlier Contains result had {count} rows and was not fully inspected'
        pending = dict(query_id=str(i+1), history_issued_at=receipt['submitted_at'],
            query=dict(state='DC',operation='search',name=receipt['term'],url=SEARCH,
                       filter_label=filter_label,source_kind='state_portal'))
        record['completed'].append({**pending, **search_history.complete_receipt(record,pending,
            {'rows':receipt['rows']},receipt['completed_at'])})
    return search_history.attach(record,result,store=store)


def interpret(master, scope, details, *, store=None, include_records=False):
    checked_scope(scope)
    records = []
    for source, fields in details:
        address = source['licenseeAddress']
        expires = source_date(fields['Expiration Date'], optional=True)
        status = master.licensed_charity_status(fields['License Status'], expires)
        if fields['License Activity'] == 'Charitable Exempt' and status in {'Current','Upcoming Filing'}:
            status = 'Exempt'
        record_name=fields['Trade Name'] if fields['Licensee']=='N/A' else fields['Licensee']
        records.append(dict(name=record_name, aliases=[] if fields['Trade Name'] in {'N/A',record_name} else [fields['Trade Name']],
            identifier=fields['License Number'],raw_status=fields['License Status'],status=status,
            expiration=expires,location='' if address['state']=='DC' else ', '.join(v for v in [address['city'],address['state']] if v),
            street=' '.join(v for v in [address['streetAddress1'],address['streetAddress2']] if v),
            postal_code=address['zip5'] or '',region=address['state'] or '',
            _dc_source_address=dict(address),
            license_category=fields['License Activity'],url=SEARCH,
            renewal=source_date(fields['Issue Date']),renewal_label='Issue Date',
            renewal_type='current_issue_date',initial='',initial_label=''))
    context = master.REVIEWED_NAME_CONTEXT.set({scope['ein']:tuple(scope['alternate_names'])})
    try:
        org=master.checker.Organization(scope['name'],scope['ein'])
        deadline=time.monotonic()+max(0,min(10,scope['expires']-time.time()))
        if len(master.distinctive_match_tokens(scope['name']))<2:
            master.dc_screen_generic_candidates(org,records,deadline)
        freshness='Source: the current BOSS licensing search, inspected in the browser during this run; corporate entity standing is separate.'
        receipts = retained_receipts(scope)
        scope_note = master.dc_boss_narrowed_search_note(receipts) if any(r.get('narrowing') for r in receipts) else ''
        if scope_note:
            freshness += ' ' + scope_note
        result=master.licensed_charity_result(org,'DC',records,deadline,SEARCH,freshness=freshness)
        data=master.response_data_for_lookup(result,'',org,scope['name'],scope['ein'],'DC',
            time.perf_counter()-max(0,time.time()-scope['issued']))
    finally:
        master.REVIEWED_NAME_CONTEXT.reset(context)
    data.update(dc_discovery_source=KIND,reviewed_alternate_names=scope['alternate_names'])
    data=attach_receipts(scope,data,store=store)
    return (data,records,getattr(result,'_cc_identity_review',None)) if include_records else data


def finish(master, scope, outcome, *, store=None):
    details=completed_details(scope,outcome)
    data,records,review=interpret(master,scope,details,store=store,include_records=True)
    selected=data.get('matched_registry_identifier') if data.get('success') is True else None
    # A pending choice can coexist with an already confirmed record. Rejecting
    # that choice may select the confirmed record, so retain its source image
    # through the same signed review instead of returning a status without it.
    targets=[r for r in records if r['identifier']==selected] if selected else [
        r for r in records if r.get('_identity_outcome') in {'accepted','possible','conflict'}]
    requests=[]
    for row in targets:
        # Preserve all identity choices even when the bounded image allowance
        # cannot photograph them all. This never accepts a candidate.
        requests.append(dict(state='DC',operation='detail',deadline_schema=1,ein=scope['ein'],
            run_id=scope['id'],issued_at=scope['issued'],expires_at=scope['source_expires'],url=SEARCH,
            inspection_snapshot_schema=1, archive_expires_at=scope['expires'],
            name=row['name'],identifier=row['identifier'],raw_status=row['raw_status'],
            expiration=row['expiration'].isoformat() if row.get('expiration') else '',
            result_raw_status=data.get('raw_status_text','')))
    if not requests:
        return dict(phase='complete',result=data)
    serial=lambda v:json.loads(json.dumps(v,default=lambda x:x.isoformat() if isinstance(x,date) else str(x)))
    capture_scope={**scope,'phase':'capture','result':serial(data),'review_context':serial(review),
                   'capture_requests':requests}
    return dict(phase='capture',result=data,token=master.identity_review_pack(capture_scope),requests=requests)


def capture(master, scope, payloads, *, store=None):
    checked_scope(scope)
    from deployment.dc_boss_evidence import fields
    from deployment.state_snapshots import archive
    if scope.get('phase')!='capture' or not isinstance(payloads,list) or len(payloads)>len(scope['capture_requests']):
        raise ValueError('DC capture scope changed')
    data=copy.deepcopy(scope['result']);refs=[];seen=set()
    for payload in payloads:
        if not isinstance(payload,dict) or payload.get('ok') is not True:
            raise ValueError('DC source image incomplete')
        d=payload.get('request')
        if not any(same_request(d,expected) for expected in scope['capture_requests']) or d['identifier'] in seen:
            raise ValueError('DC source image belongs to another record')
        seen.add(d['identifier'])
        stamp=payload.get('captured_at')
        observed_fields=fields(payload.get('url'),payload.get('public_text'),d)
        if (type(stamp) not in (int,float) or not d['issued_at']-CLOCK_SKEW_SECONDS<=stamp<=min(time.time()+CLOCK_SKEW_SECONDS,d['expires_at'])
                or not observed_fields or observed_fields!=payload.get('source_fields')
                or not isinstance(payload.get('image'),str) or not 1<=len(payload['image'])<=4_000_000):
            raise ValueError('DC source image binding changed')
        ref=archive(dict(kind='image',state='DC',ein=scope['ein'],run_id=scope['id'],
            source_url=payload['url'],captured_at=stamp,content=payload['image'],
            identifier=d['identifier'],record_name=d['name'],organization_name=scope['name'],
            public_text=payload['public_text'],**({'dc_source_panel':payload['source_panel']} if payload.get('source_panel') is not None else {}),
            capture_note='Original BOSS charitable-license detail from this lookup; identity and status are interpreted by the master.'),
            ein=scope['ein'],state='DC',run_id=scope['id'],store=store)
        refs.append(ref)
        if data.get('success') is True and data.get('matched_registry_identifier')==d['identifier']:
            data.update(evidence_url=ref['url'],evidence_capture='captured',evidence_captured_at=stamp)
    review=copy.deepcopy(scope.get('review_context'))
    if review:
        for row in review['records']:
            ref=next((r for r in refs if r['identifier']==row['identifier'] and r['record_name']==row['name']),None)
            if ref:row['evidence_url']=ref['url']
        master.attach_identity_review(data,review)
    return attach_receipts(scope,data,store=store,refs=refs)


def unavailable(scope,outcome,*,store=None):
    checked_scope(scope)
    if not isinstance(outcome,dict) or outcome.get('ok') is not False:
        raise ValueError('DC failure observation invalid')
    observed=outcome.get('request')
    expected=request(scope,'discover',terms=scope['terms']) if not scope.get('targets') else request(scope,'inspect',
        targets=[dict(identifier=r['licenseNumber'],name=r['licenseeName'],license_id=r['licenseId']) for r in scope['targets']])
    reason=outcome.get('reason')
    if not same_request(observed,expected) or not isinstance(reason,str) or not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,100}',reason):
        raise ValueError('DC failure belongs to another query')
    # Only an observed submitted request timeout establishes source slowness.
    # The overall lookup clock also includes our connector's slot queue.
    timed_out=reason == 'source_response_timeout'
    unreachable=(timed_out or reason in {'source_verification_required','source_response_failed','unexpected_source_route'}
                 or bool(re.fullmatch(r'source_http_(?:401|403|408|429|500|502|503|504)',reason)))
    explanation=('The state did not return a usable response within its source time allowance.' if timed_out else
        'The source requested user validation.' if reason=='source_verification_required' else
        'The state service returned an error while searching.' if reason.startswith('source_http_') else
        'The source opened a sign-in or unexpected page.' if reason=='unexpected_source_route' else
        'The state response did not complete.' if reason=='source_response_failed' else
        'The check exhausted its overall workflow allowance, which includes browser queue time; source unavailability was not established.' if reason=='source_lookup_deadline' else
        'The returned source information could not be verified completely.')
    note=('DC BOSS did not complete its charitable-license search or required detail inspection. '
          'No registration status was established. '+
          explanation)
    result=dict(state='DC',ein=scope['ein'],organization_name=scope['name'],status='Site Not Reachable' if unreachable else 'Unable to Confirm',
        success=False,reason_code='DC_BOSS_SEARCH_INCOMPLETE',status_reason='DC_BOSS_SEARCH_INCOMPLETE',
        comments=note,source_note=note,source_url=SEARCH,reviewed_alternate_names=scope['alternate_names'],
        dc_discovery_source=KIND,dc_boss_source_observation=reason)
    if timed_out:
        result['reason_code']='DC_BOSS_SOURCE_UNRESPONSIVE'
        result['source_availability']={'schema':1,'kind':'deadline_exhausted','signal':reason,'terminal':True}
    elif unreachable:result['source_availability']={'schema':1,'kind':'source_error','signal':'DC_BOSS_SOURCE_ERROR'}
    if scope.get('receipts'):
        return attach_receipts(scope,result,store=store)
    receipts=outcome.get('receipts',[])
    if isinstance(receipts,list) and 0<len(receipts)<len(scope['terms']):
        prefix={**scope,'terms':scope['terms'][:len(receipts)]}
        validated,_=searches(prefix,dict(ok=True,request=request(prefix,'discover',terms=prefix['terms']),receipts=receipts))
        return attach_receipts({**scope,'receipts':validated},result,store=store)
    return result


def handle(master,payload,owner,*,store=None):
    action=payload.get('action')
    if action=='dc-boss-start':
        if payload.get('mode','standard')!='standard':
            raise ValueError('DC BOSS discovery is scoped to standard staging checks')
        return start(master,payload,owner)
    scope=master.identity_review_unpack(payload.get('token'),*owner)
    checked_scope(scope)
    if action=='dc-boss-search' and 'targets' not in scope and scope.get('phase') is None:
        outcome=payload.get('outcome')
        response=(dict(phase='complete',result=unavailable(scope,outcome,store=store))
                  if isinstance(outcome,dict) and outcome.get('ok') is False
                  else prepare_details(master,scope,outcome,store=store))
    elif action=='dc-boss-finish' and scope.get('targets') and scope.get('phase') is None:
        outcome=payload.get('outcome')
        response=finish_inspection(master,scope,outcome,store=store)
    elif action=='dc-boss-capture' and scope.get('phase')=='capture':
        response=dict(phase='complete',result=capture(master,scope,payload.get('completions'),store=store))
    else:
        raise ValueError('DC continuation phase changed')
    if isinstance(response.get('result'),dict):
        response['result'].update(app_version=master.APP_VERSION,execution_version=master.APP_VERSION)
    return response
