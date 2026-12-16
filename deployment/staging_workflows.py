"""Authenticated staging transport to the existing optimized master-worker pool.

No state interpretation lives here. The worker runs the same merged master;
the staging master retains access checks and signs its own identity reviews.
Production origins and service IDs cannot enable this route.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request

ORIGIN = 'https://instant-compliance-snapshot-api-hn4v.onrender.com'
STAGING = {
    'srv-d8a38lnavr4c73d4ib30': 'https://instant-compliance-snapshot-api-staging-8dnk.onrender.com',
    'srv-d82afqjrjlhs738j7or0': 'https://instant-compliance-snapshot-api-staging.onrender.com',
}
TRIAL_BROWSER_RESERVED_SLOTS = 8


def trial_settled_slots(count):
    """The trial has nine browser states but reserves only eight queue slots.

    Browser completion may reach nine; release acknowledgements count reserved
    slots, not states. Keep the queue's own lower-bound/type validation.
    """
    return min(count, TRIAL_BROWSER_RESERVED_SLOTS) if type(count) is int else count


def enabled(master):
    return (master.APP_VERSION.endswith('-staging')
        and os.environ.get('CE_STAGING_WORKFLOW_ORIGIN') == ORIGIN
        and os.environ.get('PUBLIC_BASE_URL') == STAGING.get(os.environ.get('RENDER_SERVICE_ID'), 'disabled')
        and len(os.environ.get('CE_STAGING_WORKFLOW_KEY', '')) >= 40
        and len(master.NY_CONNECTOR_SIGNING_KEY) >= 32)


def call(path, payload=None, key=None):
    if not re.fullmatch(r'/api/lab/workflows(?:/[a-f0-9-]{36}(?:/(?:cancel|release-external))?)?', path):
        raise ValueError('Invalid workflow route')
    headers = {'Authorization': 'Bearer ' + os.environ['CE_STAGING_WORKFLOW_KEY'], 'Content-Type': 'application/json'}
    if key: headers['Idempotency-Key'] = key
    request = urllib.request.Request(ORIGIN + path, headers=headers,
        data=json.dumps(payload).encode() if payload is not None else None)
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(4_000_001)
        if len(data) > 4_000_000: raise ValueError('Workflow response too large')
        return json.loads(data)


def pack(master, record):
    body = base64.urlsafe_b64encode(json.dumps(record, separators=(',', ':'), sort_keys=True).encode()).rstrip(b'=')
    signature = hmac.new(master.NY_CONNECTOR_SIGNING_KEY.encode(), b'cc-workflow-v1.' + body, hashlib.sha256).hexdigest()
    return body.decode() + '.' + signature


def unpack(master, token, owner):
    if not isinstance(token, str) or not 65 < len(token) < 2500: raise ValueError('Invalid workflow token')
    body, signature = token.rsplit('.', 1)
    expected = hmac.new(master.NY_CONNECTOR_SIGNING_KEY.encode(), b'cc-workflow-v1.' + body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected): raise ValueError('Invalid workflow token')
    record = json.loads(base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)))
    if (record['owner'] != owner or record['version'] != master.APP_VERSION
            or not record['issued'] <= time.time() < record['expires'] <= record['issued'] + 1500):
        raise ValueError('Workflow expired or belongs to another session')
    if not re.fullmatch(r'[a-f0-9-]{36}', record['id']): raise ValueError('Invalid workflow identity')
    return record


def prepare(master, payload, owner, *, transport=None, external_states=None, external_slots=None, sales_cutoff_seconds=None):
    name, ein = payload.get('organization_name'), payload.get('ein')
    aliases = payload.get('alternate_names', [])
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 300: raise ValueError('Organization name required')
    if not isinstance(ein, str) or not re.fullmatch(r'\d{2}-?\d{7}', ein): raise ValueError('Valid EIN required')
    if (not isinstance(aliases, list) or len(aliases) > 32
            or any(not isinstance(n, str) or not 1 <= len(n.strip()) <= 300 for n in aliases)):
        raise ValueError('Invalid alternate names')
    states = payload.get('states', [])
    if not isinstance(states, list) or not states or any(s not in master.SUPPORTED_STATES for s in states):
        raise ValueError('Select supported states')
    mode = payload.get('mode', 'standard')
    if mode not in ('sales', 'standard'): raise ValueError('Invalid mode')
    from deployment.lab_identity import trial_identity
    if mode == 'sales' and trial_identity():
        aliases = []
    nonce = payload.get('request_id')
    if not isinstance(nonce, str) or not re.fullmatch(r'[a-f0-9-]{36}', nonce): raise ValueError('Invalid request ID')
    external = sorted(set(states) & ({'IL', 'GA'} if external_states is None else set(external_states)))
    internal = sorted(set(states) - set(external))
    if not internal and not (mode == 'sales' and external and not aliases):
        raise ValueError('Use the browser connector for these states')
    request = {'organization_name': name.strip(), 'ein': ein, 'alternate_names': aliases,
        'states': internal, 'mode': mode, 'kind': 'registration',
        'state_concurrency': 20 if mode == 'sales' else 15,
        'external_state_slots': len(external) if external_slots is None else min(len(external), external_slots)}
    if sales_cutoff_seconds is not None:
        request['sales_cutoff_seconds'] = sales_cutoff_seconds
    idempotency = hashlib.sha256(json.dumps([owner, nonce]).encode()).hexdigest()
    accepted = (call if transport is None else transport)('/api/lab/workflows', request, idempotency)
    now = int(time.time())
    record = {'id': accepted['id'], 'owner': owner, 'issued': now, 'expires': now + 1500,
        'version': master.APP_VERSION, 'ein': master.canonical_ein_digits(ein), 'name': name,
        'states': internal, 'mode': mode}
    return {'token': pack(master, record), 'external_states': external, 'state_concurrency': request['state_concurrency']}


def public_result(master, job, record):
    # A retry can retain its earlier response while the final attempt runs.
    # Publish only settled jobs so that response cannot overwrite the retry.
    if job.get('phase') != 'done': return None
    result = job.get('result')
    if not isinstance(result, dict):
        worker_failed = job.get('error') == 'WORKER_TASK_FAILED'
        return {'ein': record['ein'], 'organization_name': record['name'], 'state': job['state'],
            'app_version': master.APP_VERSION, 'status': 'Unable to Confirm', 'success': False,
            'status_reason': 'WORKER_TASK_FAILED' if worker_failed else
                'SALES_TIME_LIMIT' if record['mode'] == 'sales' else 'WORKFLOW_INCOMPLETE',
            'comments': ('The worker stopped before returning a registry result. Retry this state to confirm its status.'
                         if worker_failed else
                         'The state check did not complete within this run. Registration status remains unconfirmed.')}
    if (master.canonical_ein_digits(str(result.get('ein', ''))) != record['ein']
            or result.get('state') != job['state'] or job['state'] not in record['states']
            or result.get('app_version') != os.environ.get('CE_STAGING_WORKFLOW_VERSION')):
        raise ValueError('Worker result identity or release mismatch')
    data = {key: value for key, value in result.items() if not key.startswith(('lab_', '_worker_'))}
    data['execution_version'] = data['app_version']
    data['app_version'] = master.APP_VERSION
    if (job['state'] == 'OK' and record['mode'] == 'standard' and data.get('success') is False
            and data.get('reason_code') in {'OK_SEARCH_VERIFICATION_PENDING', 'OK_DETAIL_VERIFICATION_PENDING'}
            and master.trial_identity()):
        data.update(status='Site Not Reachable', source_availability={'schema':1, 'kind':'source_error'})
        from deployment.ok_source import DETAIL_URL
        source = str(data.get('source_url') or '')
        identifier = source.removeprefix(DETAIL_URL) if source.startswith(DETAIL_URL) else ''
        if identifier == '' or re.fullmatch(r'[0-9]{1,20}', identifier):
            scope = {k:record[k] for k in ('id','owner','ein','name','issued','expires','version')}
            data['ok_verified_filing'] = master.identity_review_pack(
                dict(scope, kind='ok-verified-filing-v1', identifier=identifier))
    context = result.get('_worker_identity_review')
    if context:
        master.attach_identity_review(data, context)
    if hasattr(master, 'confirmation_result_for_public'):
        master.confirmation_result_for_public(data)
    if job['state'] in {'WI','DC'}:
        try:
            from deployment.desktop_source_evidence import describe
            request=describe(result)
            if request:data['desktop_evidence_request']=request
        except Exception:pass
    return data


def poll_results(master, jobs, record, received):
    # Receipts acknowledge only this client’s in-memory copy. Full polls are
    # still used for recovery and late Wisconsin / D.C. evidence reconciliation.
    if not isinstance(received, list) or len(received) > 38 or any(
            not isinstance(state, str) or state not in record['states'] for state in received):
        raise ValueError('Invalid received states')
    wanted = set(record['states']).difference(received)
    rows = []
    for job in jobs:
        if job['state'] not in wanted:
            continue
        if (job['state'] == 'KY' and record['mode'] == 'standard' and 'HI' in record['states']
                and job['phase'] == 'done' and (job.get('result') or {}).get('status_reason') == 'KY_MATCHED_FILING_PERIOD_UNVERIFIED'):
            hi = next((other for other in jobs if other['state'] == 'HI'), None)
            if hi and hi['phase'] in {'queued','running'}:
                continue
            if hi and hi['phase'] == 'done' and isinstance(hi.get('result'), dict) and not hi.get('error'):
                updated = master.reconcile_ky_workflow_period(job['result'], hi['result'], record['ein'])
                job = dict(job, result=updated)
        row = public_result(master, job, record)
        if row is not None:
            rows.append(row)
    return rows


def connector_identity(status, record):
    """Expose only master-reviewed names from this workflow's settled preparation."""
    if record['mode'] != 'sales': return None
    preparation = status.get('preparation', [])
    if len(preparation) != 1 or preparation[0].get('phase') != 'done': return None
    job = preparation[0]
    value = job.get('result')
    unavailable = {'ready': True, 'confirmed': False, 'names': []}
    if job.get('error') or not isinstance(value, dict): return unavailable
    names = value.get('reviewed_names')
    if (job.get('state') != '@sales_identity' or value.get('state') != '@sales_identity'
            or value.get('ein') != record['ein']
            or value.get('app_version') != os.environ.get('CE_STAGING_WORKFLOW_VERSION')
            or not isinstance(names, list) or len(names) > 32
            or any(not isinstance(n, str) or not 1 <= len(n.strip()) <= 300 for n in names)):
        return unavailable
    return {'ready': True, 'confirmed': not value.get('errors'), 'names': names}


def handle(master, handler, *, trial_queue=None):
    from deployment.lab_identity import trial_identity
    trial = trial_identity() if trial_queue is not None else None
    if not enabled(master) and not trial:
        handler._send_json(503, {'error': 'Optimized staging execution is not enabled.'}); return
    if trial_queue is not None and not trial:
        handler._send_json(404, {'error': 'Not found'}); return
    def transport(path, payload=None, key=None):
        if trial is None:
            return call(path, payload, key)
        # Same durable queue API, addressed in-process to this isolated pool.
        # Never send trial work to the protected staging execution origin.
        from deployment.durable_queue import normalize_submission
        scope = 'private-performance-lab'
        if path == '/api/lab/workflows':
            prepared = normalize_submission(payload, master.SUPPORTED_STATES)
            if (trial.get('permanent_staging') and prepared['mode'] == 'standard'
                    and 'FL' in prepared['states'] and fl_license_token):
                from deployment.fl_license_proof import verify
                proof = verify(master, fl_license_token, owner, prepared['organization_name'], prepared['ein'])
                if proof is not None:
                    prepared['_fl_verified_license'] = proof
            ident, created = trial_queue.submit(scope, key, prepared, master.APP_VERSION, (*master.IDENTITY_STATES, 'IRS'))
            return {'id': ident, 'created': created}
        match = re.fullmatch(r'/api/lab/workflows/([a-f0-9-]{36})(?:/(cancel|release-external))?', path)
        if not match: raise ValueError('Invalid trial workflow path')
        ident, action = match.groups()
        if action == 'cancel': return trial_queue.cancel(scope, ident)
        if action == 'release-external':
            return trial_queue.release_external_slots(scope, ident, (payload or {}).get('settled_count'))
        return trial_queue.status(scope, ident)
    action = None
    try:
        length = int(handler.headers.get('Content-Length', '0'))
        if not 0 < length <= 32768: raise ValueError('Invalid workflow input size')
        payload = json.loads(handler.rfile.read(length))
        if not isinstance(payload, dict): raise ValueError('Object required')
        email = master.normalize_email(payload.get('email', ''))
        device = master.normalize_device_id(payload.get('device_id', ''))
        passcode = str(payload.get('admin_passcode', '')).strip()
        if master.staging_access_error(email, passcode) or not master.is_verified_internal_passcode(email, passcode):
            handler._send_json(403, {'error': 'Sign in with authorized Compliance Express access.'}); return
        owner = [email, device]
        action = payload.get('action')
        fl_license_token = payload.get('fl_license_token')
        if action == 'start':
            if payload.get('consent') is not True: raise ValueError('Consent is required')
            from deployment.lab_identity import trial_sales_cutoff
            cutoff = trial_sales_cutoff(payload, trial)
            data = prepare(master, payload, owner, transport=transport,
                           external_states=({'NY', 'IL', 'GA', 'AL', 'NC', 'NV', 'TN', 'NM', 'MS'} |
                               ({'DC'} if trial.get('permanent_staging') and payload.get('dc_boss_firstpass') is True and payload.get('mode')=='standard' else set()) |
                               ({'OK'} if trial.get('permanent_staging') and payload.get('ok_firstpass') is True and payload.get('mode')=='standard' else set()) |
                               ({'ND'} if payload.get('nd_firststop') is True and payload.get('mode') == 'standard' else set())) if trial else None,
                           external_slots=TRIAL_BROWSER_RESERVED_SLOTS if trial else None,
                           sales_cutoff_seconds=cutoff if 'sales_cutoff_seconds' in payload else None)
            if trial:
                data['progressive_external_release'] = True
        else:
            record = unpack(master, payload.get('token'), owner)
            path = '/api/lab/workflows/' + record['id']
            if action == 'poll':
                if trial and 'settled_count' in payload:
                    transport(path + '/release-external', {'settled_count': trial_settled_slots(payload['settled_count'])})
                status = transport(path)
                if (status.get('source_version') != os.environ.get('CE_STAGING_WORKFLOW_VERSION')
                        or status.get('ein') != record['ein']): raise ValueError('Worker release mismatch')
                data = {key: status[key] for key in ('phase','completed','total','submitted','deadline','started','finished')}
                data['results'] = poll_results(master, status['jobs'], record, payload.get('received_states', []))
                if trial and trial.get('permanent_staging') and record['mode'] == 'standard' and 'FL' in record['states']:
                    florida = next((row for row in data['results'] if row['state'] == 'FL'), None)
                    if florida is not None:
                        from deployment.fl_license_proof import issue
                        proof = issue(master, record, florida)
                        if proof:
                            data['fl_license_proof'] = proof
                identity = connector_identity(status, record)
                if identity is not None: data['connector_identity'] = identity
            elif action in ('cancel', 'release-external'):
                update = {}
                if trial and action == 'release-external' and 'settled_count' in payload:
                    update['settled_count'] = trial_settled_slots(payload['settled_count'])
                transport(path + '/' + action, update)
                data = {'ok': True}
            else: raise ValueError('Invalid workflow action')
        handler._send_json(200, data, {'Cache-Control': 'no-store'})
    except (ValueError, TypeError, KeyError, UnicodeError) as exc:
        if trial and trial.get('permanent_staging') and action == 'start':
            from deployment.durable_queue import Conflict
            if (isinstance(exc, Conflict)
                    and str(exc) == 'This organization already has different work in progress'):
                handler._send_json(409, {'code': 'WORKFLOW_ADMISSION_BUSY',
                    'error': 'A prior check for this organization is still finishing. This check has not started.'})
                return
        handler._send_json(400, {'error': 'Invalid or expired workflow. Start a new check.'})
    except urllib.error.HTTPError as exc:
        handler._send_json(429 if exc.code == 429 else 503, {'error': 'State-check workers are temporarily unavailable. Retry this check.'})
    except Exception as exc:
        master.log_error('Optimized workflow failed: ' + type(exc).__name__)
        handler._send_json(503, {'error': 'State-check progress is temporarily unavailable. Retry this check.'})
