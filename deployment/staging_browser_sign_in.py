"""Staging browser sign-in with the existing private staging key.

The session authorizes browser assets and same-origin Aurora form requests.
The application still verifies request credentials and ownership.
"""
import hmac
from http.cookies import CookieError, SimpleCookie
import re
import secrets
import time
from urllib.parse import parse_qs

PATH = '/staging-sign-in'
VERIFY_PATH = '/api/staging-access'
# Aurora refers to these optional icons, which are absent from the staging assets.
EMPTY_ICONS = frozenset({'/favicon.ico', '/favicon-16x16.png',
                         '/favicon-32x32.png', '/favicon-192x192.png'})
COOKIE = '__Host-cc-staging-browser'
SESSION_SECONDS = 3600
TOKEN = re.compile(r'(\d{10})\.([a-f0-9]{32})\.([a-f0-9]{64})')


AURORA_POSTS = frozenset({
    '/api/check', '/api/checks-completed', '/api/discover-names',
    '/api/final-four-connector', '/api/funnel/event', '/api/identity-review',
    '/api/ny-connector', '/api/report', '/api/workflow',
})


def valid_aurora_post(handler, key, origin):
    return (handler.command == 'POST'
            and handler.path in AURORA_POSTS
            and not handler.headers.get('Authorization')
            and handler.headers.get('Origin') == origin
            and handler.headers.get('Sec-Fetch-Site') == 'same-origin'
            and handler.headers.get_content_type() == 'application/json'
            and valid_session(handler.headers.get('Cookie', ''), key))


def signature(key, value):
    return hmac.digest(key.encode(), b'cc-staging-browser-v1\0' + value.encode(), 'sha256').hex()


def valid_session(header, key, now=None):
    if len(header) > 8192 or COOKIE not in header:
        return False
    try:
        cookie = SimpleCookie(header).get(COOKIE)
    except CookieError:
        return False
    found = TOKEN.fullmatch(cookie.value) if cookie else None
    if not found:
        return False
    expires, nonce, supplied = found.groups()
    now = time.time() if now is None else now
    return now < int(expires) <= now + SESSION_SECONDS and hmac.compare_digest(
        supplied, signature(key, expires + '.' + nonce))


def new_session(key, now=None):
    now = time.time() if now is None else now
    value = f'{int(now) + SESSION_SECONDS}.{secrets.token_hex(16)}'
    return f'{COOKIE}={value}.{signature(key, value)}; Path=/; Secure; HttpOnly; SameSite=Strict'


def verify_unlock(handler, key, origin, verify_account):
    """Check the same account and key used by the workflow, before showing Unlocked."""
    auth = handler.headers.get('Authorization', '')
    same_site = (handler.headers.get('Origin') == origin
                 and handler.headers.get('Sec-Fetch-Site') == 'same-origin')
    email = handler.headers.get('X-CC-Staging-Email', '')
    headers = {'Cache-Control': 'no-store'}
    if (not same_site or handler.headers.get('Content-Length', '0') != '0'
            or handler.headers.get('Transfer-Encoding') or not auth.startswith('Bearer ')
            or not hmac.compare_digest(auth[7:].encode(), key.encode())
            or not verify_account(email, auth[7:])):
        handler.close_connection = True
        return handler._send_json(403, {'error': 'Staging sign-in required.'}, headers)
    headers['Set-Cookie'] = new_session(key)
    return handler._send_json(200, {'verified': True}, headers)


def form(handler, status=200, include_body=True):
    message = '<p role="alert">The staging passcode was rejected.</p>' if status == 403 else ''
    body = f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CharityClarity staging sign-in</title>
<style>body{{font:1rem system-ui;color:#102b55;max-width:34rem;margin:4rem auto;padding:0 1.25rem}}label,input,button{{display:block;margin:0.8rem 0}}input,button{{font:inherit;padding:.55rem}}input{{width:min(95%,26rem)}}button{{background:#102b55;color:white;border:0;border-radius:.3rem}}:focus-visible{{outline:3px solid #43659a;outline-offset:3px}}</style>
<main><h1>CharityClarity staging</h1>
<p>Enter your staging passcode to open Aurora.</p>{message}
<form method="post" action="{PATH}" autocomplete="off">
<label for="passcode">Staging passcode</label>
<input id="passcode" name="passcode" type="password" minlength="40" maxlength="512" autocomplete="off" required>
<button type="submit">Open Aurora</button></form></main></html>'''.encode()
    handler.send_response(status)
    handler.send_header('Content-Type', 'text/html; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Referrer-Policy', 'same-origin')
    handler.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    handler.end_headers()
    if include_body:
        handler.wfile.write(body)


def sign_in(handler, key, origin):
    # A same-origin HTML form is the only session-issuing operation.
    try:
        length = int(handler.headers.get('Content-Length', 0))
        if handler.headers.get('Transfer-Encoding') or not 1 <= length <= 2048:
            raise ValueError('Invalid sign-in request')
        timeout = handler.connection.gettimeout()
        handler.connection.settimeout(4)
        try:
            body = handler.rfile.read(length)
        finally:
            handler.connection.settimeout(timeout)
        if (len(body) != length or handler.headers.get('Origin') != origin
                or handler.headers.get_content_type() != 'application/x-www-form-urlencoded'):
            raise ValueError('Invalid sign-in request')
        inputs = parse_qs(body.decode('utf-8'), strict_parsing=True, max_num_fields=1, errors='strict')
        if set(inputs) != {'passcode'} or len(inputs['passcode']) != 1:
            raise ValueError('Invalid sign-in request')
        if not hmac.compare_digest(inputs['passcode'][0].encode(), key.encode()):
            raise ValueError('Invalid sign-in request')
    except (ValueError, OSError):
        handler.close_connection = True
        return form(handler, 403)
    handler.send_response(303)
    handler.send_header('Location', '/?collector_layout=duo')
    handler.send_header('Set-Cookie', new_session(key))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Content-Length', '0')
    handler.end_headers()
