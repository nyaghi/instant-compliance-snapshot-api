"""Offline NJ replay of independently captured sources; never a fresh live pass.

The caller supplies the immutable QA evidence directory. Browser and HTTP I/O
are replayed; records, native images and expected standings come from originals.
No network, production database, generated organizations or cloned images.
"""
import argparse
import copy
import hashlib
import io
import json
import socket
import sys
import threading
import time
import traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registry_snapshot_server as m
from deployment import state_snapshots as snapshots
from deployment import source_visual_adapters as visuals
from deployment.nj_public_contract import configuration_schema, view_from_page
from deployment.completed_response_history import nj_rows
from deployment import nj_unnumbered_review as unnumbered
from PIL import Image
from pypdf import PdfReader

BASE = 'https://charportal.dca.njoag.gov'
SEARCH = BASE + '/Charity-Registration/CHR-Public-Search-Page/'


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class ReplayResponse:
    def __init__(self, url, raw, kind):
        self.url = url
        self.raw = raw
        self.status_code = self.status = 200
        self.headers = {'Content-Type': 'application/' + kind}

    def iter_content(self):
        yield self.raw

    def json(self):
        return json.loads(self.raw)

    def close(self):
        pass


class CapturedTransport:
    def __init__(self, folder, capture):
        self.folder, self.capture = folder, capture
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def request(self, method, url, **kwargs):
        self.calls.append((method, url))
        assert kwargs['verify'] and kwargs['stream'] and not kwargs['allow_redirects']
        assert url.startswith(BASE + '/')
        if '/GetListViewConfiguration/' in url:
            value = load(self.folder / 'configuration.json')
            # Only transport credentials are placeholders. Source records unchanged.
            value['layouts'][0]['Base64SecureConfiguration'] = 'offline-session-only'
            return ReplayResponse(url, json.dumps(value).encode(), 'json')
        if '/_layout/tokenhtml' in url:
            return ReplayResponse(url, b'<input name="__RequestVerificationToken" value="offline-token">', 'html')
        if '/_services/entity-grid-data.json/' in url:
            query = kwargs['json']
            assert query['search'] == self.capture['query']['search']
            assert query['page'] == 1
            assert not any(query.get(k) for k in ['filter', 'metaFilter', 'odataFilterQuery', 'nlSearchFilter'])
            return ReplayResponse(url, (self.folder / 'ein-grid.json').read_bytes(), 'json')
        if '/CHR-Public-Details-Page/' in url:
            from urllib.parse import urlsplit, parse_qs
            rid = parse_qs(urlsplit(url).query)['id'][0]
            detail = next(d for d in self.capture['details'] if d['record_id'] == rid)
            return ReplayResponse(url, (self.folder / detail['detail_file']).read_bytes(), 'html')
        assert url == SEARCH, url
        return ReplayResponse(url, (self.folder / 'search-page.html').read_bytes(), 'html')


def bound_request(query, data, url):
    class CapturedRequest:
        pass
    request = CapturedRequest()
    request.url, request.method, request.post_data_json = url, 'POST', query
    response = SimpleNamespace(url=url, status=200, headers={'content-type': 'application/json'}, json=lambda: data)
    request.response = lambda: response
    return request


class CapturedGridPage:
    """Browser I/O replay. Every response/detail comes from this org's capture.

    Rendered row strings are an I/O test double derived from the source response,
    not claimed as original HTML or as independently acquired additional data.
    """
    def __init__(self, packets, source_html, details=None, unnumbered_source=None, image=None):
        self.packets, self.source_html = packets, source_html
        self.details, self.unnumbered_source, self.image = details or {}, unnumbered_source, image
        self.url, self.query, self.frames = SEARCH, '', []
        self.listeners, self.submitted = {}, []
        self.active = None
        self.keyboard = SimpleNamespace(press=self.submit)

    def goto(self, url, **kwargs):
        assert url == SEARCH
        self.url = url

    def on(self, event, callback):
        self.listeners[event] = callback

    def remove_listener(self, event, callback):
        assert self.listeners.pop(event) is callback

    def submit(self, key):
        assert key == 'Enter'
        query, data, url = self.packets[self.query]
        self.active = bound_request(query, data, url)
        self.submitted.append(self.query)
        self.frames = []
        self.listeners['request'](self.active)
        self.listeners['requestfinished'](self.active)

    def row_texts(self):
        return [' '.join(str(a.get('DisplayValue') or '') for a in row['Attributes'])
                for row in self.active.response().json()['Records']]

    def content(self):
        return self.source_html

    def wait_for_timeout(self, *args):
        raise AssertionError('Captured response was not accepted/rendered; replay must not wait indefinitely')

    def locator(self, selector):
        return GridLocator(self, selector)

    def evaluate(self, code, parameters):
        assert code == unnumbered.VIEW and self.unnumbered_source
        assert parameters['query'] == self.query
        assert parameters['expected'] == self.unnumbered_source['observed']['fields']
        return copy.deepcopy(self.unnumbered_source['observed'])

    def screenshot(self, **kwargs):
        assert self.image
        return self.image


class GridLocator:
    def __init__(self, page, selector, index=0):
        self.page, self.selector, self.index = page, selector, index
        self.first = self

    def fill(self, value, **kwargs):
        assert value in self.page.packets
        self.page.query = value

    def input_value(self):
        return self.page.query

    def wait_for(self, **kwargs):
        pass

    def is_visible(self, **kwargs):
        return self.selector != '#modalIframe'

    def inner_text(self, **kwargs):
        rows = self.page.row_texts()
        return rows[self.index] if self.selector.startswith('item:') else '\n'.join(rows) if rows else 'No records to show'

    def locator(self, selector):
        return GridLocator(self.page, 'item:row' if selector.startswith('xpath=ancestor') else selector, self.index)

    def all_inner_texts(self):
        return self.page.row_texts()

    def count(self):
        return len(self.page.row_texts()) if self.selector in ['button.ms-Link', "button[role='link']", "[role='row']", 'item:row'] else 0

    def nth(self, index):
        return GridLocator(self.page, 'item:' + self.selector, index)

    def evaluate(self, code, **kwargs):
        if 'scrollWidth' in code:
            with Image.open(io.BytesIO(self.page.image)) as im:
                return {'width': im.width, 'height': im.height}
        record = self.page.active.response().json()['Records'][self.index]
        fields = {a['Name']: a.get('DisplayValue') for a in record['Attributes']}
        return {'name': fields.get('crsm_name'), 'ein': fields.get('crsm_federalein'),
                'credential': fields.get('crsm_registrationnumber', ''), 'public_summary': True}

    def click(self, **kwargs):
        assert self.page.query in self.page.details
        url, body = self.page.details[self.page.query]
        self.page.frames = [SimpleNamespace(url=url, content=lambda: body)]


def standard_browser_replay(root, folder, capture, organization, plan=None, native=None, image=None):
    ein = organization.ein
    url = next(e['url'] for e in capture['events'] if e['file'] == 'ein-grid.json')
    grid = load(folder / 'ein-grid.json')
    packets = {ein: (capture['query'], grid, url)}
    if plan:
        for item in plan['queries_captured']:
            assert len(item['pages']) == 1
            part = item['pages'][0]
            data = load(root / f"nj100-source/org-{capture['organization']['number']:03}/name-fallback-01" / part['file'])
            packets[item['query']] = ({**capture['query'], 'search': item['query']}, data, url)
    details = {ein: (d['url'], (folder / d['detail_file']).read_text(encoding='utf8'))
               for d in capture['details'] if d.get('detail_file')}
    page = CapturedGridPage(packets, (folder / 'search-page.html').read_text(encoding='utf8'), details, native, image)
    token = m.REVIEWED_NAME_CONTEXT.set({ein: tuple(plan['reviewed_aliases'])} if plan else {})
    try:
        result = m.search_nj_with_name_fallback(page, organization)
    finally:
        m.REVIEWED_NAME_CONTEXT.reset(token)
    assert result.success, vars(result)
    assert page.submitted == [ein, *(plan['queries'] if plan else [])], page.submitted
    assert page._cc_nj_query_incomplete is False
    return result


def archive_original(run, result, image, text, url, store, out, candidate_only=False):
    run.document(url, image, 'image', text, note='Offline replay of preserved native source pixels; not a fresh search.')
    data = run.finish(result)
    assert data.get('evidence_capture') == 'captured', data.get('evidence_metrics')
    public = snapshots.persist_worker_result(None, data, {'state': 'NJ', 'payload': {'ein': run.ein}}, store=store)
    reference=public.get('evidence_url')
    records=(public.get('_worker_identity_review') or {}).get('records',[])
    if candidate_only:
        assert len(records)==1 and not reference
        reference=records[0].get('evidence_url')
    assert reference, public.get('evidence_capture')
    ident = reference.rsplit('/', 1)[1][:-4]
    reopened = snapshots.SQLiteStore(store.path)
    meta, pdf = snapshots.saved_pdf(ident, reopened)
    assert meta['source_sha256'] == digest(image)
    assert meta['ein'] == run.ein and meta['state'] == 'NJ'
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) == 1 and len(pages[0].images) == 1
    xobjects = list(pages[0]['/Resources']['/XObject'].values())
    assert len(xobjects) == 1
    xobject = xobjects[0].get_object()
    if '/DCTDecode' in xobject.get('/Filter', []):
        # pypdf's images convenience API re-encodes JPEG on extraction. Inspect
        # the actual decoded PDF stream to test preservation, not that derivative.
        embedded_bytes = xobject.get_data()
        assert embedded_bytes == image
    else:
        embedded_bytes = pages[0].images[0].data
    with Image.open(io.BytesIO(embedded_bytes)) as embedded, Image.open(io.BytesIO(image)) as original:
        assert embedded.convert('RGB').tobytes() == original.convert('RGB').tobytes()
    assert snapshots.saved_pdf(ident, reopened)[1] == pdf
    (out / f'{run.ein}.pdf').write_bytes(pdf)
    proof={'source_sha256': meta['source_sha256'], 'pdf_sha256': digest(pdf), 'pdf_pages': 1, 'pixels_identical': True}
    if candidate_only:proof.update(candidate_records=records,candidate_reference=reference)
    return proof


def selected_capture(run, result, native, raw, fields, recover=False):
    page = MagicMock()
    page.url = native['source_url']
    def goto(url, **kwargs):
        from urllib.parse import urlsplit, parse_qs
        assert parse_qs(urlsplit(url).query)['id'] == parse_qs(urlsplit(native['source_url']).query)['id']
        page.url = url
        return SimpleNamespace(status=200)
    page.goto.side_effect = goto
    values = {**fields, 'crsm_fiscalyearenddate_datepicker_description': '',
              '_source_schema': 'crsm_charitypublic', '_source_record_id': run.source_detail_hints[run.ein]['public_record_id']}
    def evaluate(js,*args):
        if js==visuals.NJ_VISIBLE_FIELDS:return copy.deepcopy(values)
        if js==visuals.NJ_PREPARE_READABLE_FIELDS:
            return {key:native['readability'][key] for key in ['einFits','nameFits','credentialFits','valueUnchanged']}
        return native['fields']['geometry']
    page.evaluate.side_effect = evaluate
    text = '\n'.join(str(x) for x in values.values())
    page.inner_text.return_value = text
    with Image.open(io.BytesIO(raw)) as im:
        page.locator.return_value.evaluate.return_value = {'width': im.width, 'height': im.height}
    if recover:
        class ReplayScreenshotTimeout(Exception):
            pass
        page.screenshot.side_effect = [ReplayScreenshotTimeout('injected timeout; supplemental recovery control'), raw]
    else:
        page.screenshot.return_value = raw
    context = MagicMock()
    context.new_page.return_value = page
    browser = MagicMock()
    browser.new_context.return_value = context
    master = SimpleNamespace(checker=SimpleNamespace(sync_playwright=MagicMock()),
        BROWSER_LOOKUP_SEMAPHORE=threading.BoundedSemaphore(1),
        launch_lookup_browser=MagicMock(return_value=browser), canonical_ein_digits=m.canonical_ein_digits,
        nj_completed_future_detail=m.nj_completed_future_detail)
    visuals.capture_selected_nj_source(master, result, run, time.monotonic() + 30)
    fact = run.visual_adapter_facts[-1]
    assert fact['outcome'] == 'captured', fact
    if recover:
        assert fact['capture_recovery'] == 'same_selected_record_once'
        assert page.screenshot.call_count == 2
    context.close.assert_called_once()
    browser.close.assert_called_once()
    return text


def unnumbered_capture(current, organization, grid, native, image):
    page = MagicMock()
    page.url = SEARCH
    page._cc_nj_query_incomplete = False
    page._cc_nj_completed_data = grid
    expected = native['observed']
    assert expected['name_fits'] and isinstance(expected['query'],str) and expected['query']
    page._cc_nj_query_diagnostic = {'query': expected['query']}
    page.evaluate.return_value = expected
    page.locator.return_value.inner_text.return_value = '\n'.join(expected['fields'].values())
    with Image.open(io.BytesIO(image)) as im:
        page.locator.return_value.evaluate.return_value = {'width': im.width, 'height': im.height}
    page.screenshot.return_value = image
    unnumbered.capture(m, page, organization, grid)
    assert current.visual_adapter_facts[-1]['outcome'] == 'captured', current.visual_adapter_facts
    return page.locator.return_value.inner_text.return_value


def run(args):
    root, out = Path(args.evidence), Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    captures = load(root / args.source_folder / 'PROGRESS.json')
    if args.numbers:
        captures = [x for x in captures if x['organization']['number'] in args.numbers]
    names_path = root / args.source_folder / 'NAME-FALLBACK-PROGRESS.json'
    names = {x['organization']['number']: x for x in load(names_path)} if names_path.exists() else {}
    assert len(captures) == len({x['organization']['ein'] for x in captures}) == args.expected_count
    store = snapshots.SQLiteStore(out / 'replay.sqlite')
    backend_path=Path(m.__file__)
    backend_hash=digest(backend_path.read_bytes())
    results = []
    with ExitStack() as stack:
        stack.enter_context(patch.object(socket, 'create_connection', side_effect=AssertionError('Offline replay forbids external network')))
        stack.enter_context(patch.object(m, 'CAPTURE_EVIDENCE_SCREENSHOTS', False))
        stack.enter_context(patch.object(m, 'CAPTURE_LIGHTWEIGHT_SOURCE_SNAPSHOT', False))
        stack.enter_context(patch.object(m, 'nj_public_query_enabled', return_value=True))
        stack.enter_context(patch.object(m, 'trial_identity', return_value=True))
        mode = m.LAB_LOOKUP_MODE_CONTEXT.set('standard')
        try:
            for capture in captures:
                org = capture['organization']
                number, ein = org['number'], org['ein']
                row = {'number': number, 'ein': ein, 'organization': org['name'], 'kind': 'offline source-backed replay', 'stages': []}
                start = time.perf_counter()
                try:
                    folder = sorted((root / args.source_folder / f'org-{number:03}').glob('attempt-*'))[-1]
                    assert capture['complete_ein_response'] and not capture.get('error')
                    for event in capture['events']:
                        if event['file']:
                            assert digest((folder / event['file']).read_bytes()) == event['sha256']
                    assert configuration_schema(load(folder / 'configuration.json'), view_from_page((folder / 'search-page.html').read_text(encoding='utf8')))
                    grid = load(folder / 'ein-grid.json')
                    url = next(e['url'] for e in capture['events'] if e['file'] == 'ein-grid.json')
                    request = bound_request(capture['query'], grid, url)
                    assert m.nj_completed_query_rows(request, ein) is not None
                    assert m.nj_completed_query_rows(request, '000000000') is None
                    assert len(nj_rows(grid)) == grid['ItemCount']
                    row['stages'].extend(['original_source_integrity', 'page_configuration_schema', 'query_bound_completion', 'wrong_query_rejection', 'completed_history_fields'])
                    organization = m.checker.Organization(org['name'], ein)
                    with snapshots.CaptureRun(org['name'], ein, 'NJ') as current:
                        if grid['ItemCount']:
                            record = capture['details'][0]
                            raw_status = record['fields']['crsm_filestanding']
                            row['raw_status'] = raw_status
                            is_unnumbered=m.nj_exact_ein_exempt_row(grid,ein) is not None
                            native_folder = root / ('nj100-standalone' if is_unnumbered else args.native_folder) / f'org-{number:03}'
                            native = load(native_folder / 'capture.json')
                            image = (native_folder / 'native.png').read_bytes()
                            assert digest(image) == native['image_sha256']
                            assert digest((native_folder / 'detail.html').read_bytes()) == native['html_sha256']
                            assert native['fields']['ein'] == ein and native['fields']['status'] == raw_status
                            assert native['fields']['geometry'] and native['fields']['nameFits']
                            if m.nj_exact_ein_exempt_row(grid, ein):
                                result = m.nj_name_exemption_result(grid, organization, time.monotonic() + 10)
                                assert result is not None and result.status == 'Exempt' and result.success
                                row['stages'].append('exact_ein_unnumbered_identity')
                                grid_folder = root / f'nj100-native/org-{number:03}'
                                original = load(grid_folder / 'grid-wrapped-capture.json')
                                grid_image = (grid_folder / 'grid-wrapped-native.png').read_bytes()
                                assert digest(grid_image) == original['image_sha256']
                                assert digest((grid_folder / 'grid-wrapped-search.html').read_bytes()) == original['html_sha256']
                                assert original['packet']['query']['search'] == ein
                                assert original['packet']['data'] == grid
                                browser_result = standard_browser_replay(root, folder, capture, organization, native=original, image=grid_image)
                                assert browser_result.status == result.status
                                text = '\n'.join(original['observed']['fields'].values())
                                assert current.visual_adapter_facts[-1]['outcome'] == 'captured'
                                row['archive'] = archive_original(current, vars(result), grid_image, text, SEARCH, store, out)
                                row['stages'].extend(['standard_browser_search_replay', 'original_unnumbered_grid', 'source_name_readable_after_wrap', 'unnumbered_adapter_replay', 'supervisor_archive', 'restart_pdf_reopen', 'original_pixel_equality'])
                                row['outcome'] = 'pass'
                            else:
                                transport = CapturedTransport(folder, capture)
                                with patch.object(m.curl_requests, 'Session', return_value=transport):
                                    found = m.search_nj_public_details(organization)
                                assert found is not None, 'Selected public transport did not finish'
                                result, body = found
                                fields = m.nj_selected_detail_fields(body)
                                assert fields['crsm_federalein'] == ein
                                assert fields['accountnumber'] == record['fields']['crsm_registrationnumber']
                                assert fields['crsm_filestanding'] == raw_status
                                expected = {'Compliant': 'Current', 'Non-Compliant': 'Delinquent', 'Retired': 'Closed / Withdrawn / Canceled', 'Exempt': 'Exempt'}[raw_status]
                                assert result.status == expected and result.success
                                assert result.verified_registry_ein == ein
                                assert not getattr(result, 'computed_due_date', '')
                                if raw_status == 'Compliant':
                                    assert result.source_confidence == 'raw_status_without_filing_period_evidence'
                                browser_result = standard_browser_replay(root, folder, capture, organization, image=image)
                                assert browser_result.status == result.status
                                assert browser_result.verified_registry_ein == result.verified_registry_ein
                                assert browser_result._cc_nj_selected_fields == fields
                                row['stages'].append('standard_browser_search_and_selection_replay')
                                data = vars(result).copy()
                                data['state'] = 'NJ'
                                text = selected_capture(current, data, native, image, fields)
                                row['archive'] = archive_original(current, data, image, text, native['source_url'], store, out)
                                row['stages'].extend(['public_transport_replay', 'original_selected_detail', 'identity_grid_detail_binding', 'standing_interpretation', 'no_invented_deadline', 'selected_visual_adapter_replay', 'supervisor_archive', 'restart_pdf_reopen', 'original_pixel_equality'])
                                # Supplemental fault injection uses this same original, not another organization.
                                with snapshots.CaptureRun(org['name'], ein, 'NJ') as recovery:
                                    recovery.source_detail_hints = copy.deepcopy(current.source_detail_hints)
                                    selected_capture(recovery, data, native, image, fields, recover=True)
                                row['supplemental_recovery_control'] = 'same_record_screenshot_timeout_recovered'
                                row['outcome'] = 'pass'
                        else:
                            plan = names[number]
                            assert not plan.get('error')
                            assert len(plan['queries']) == len(plan['queries_captured'])
                            for event in plan['events']:
                                if event['file']:
                                    assert digest((root / f'nj100-source/org-{number:03}/name-fallback-01' / event['file']).read_bytes()) == event['sha256']
                            aliases_token = m.REVIEWED_NAME_CONTEXT.set({ein: tuple(plan['reviewed_aliases'])})
                            try:
                                assert m.nj_name_fallback_queries(organization) == plan['queries']
                                for query in plan['queries_captured']:
                                    assert query['complete']
                                    for part in query['pages']:
                                        named = load(root / f'nj100-source/org-{number:03}/name-fallback-01' / part['file'])
                                        assert named['PageNumber'] == part['page']
                                        assert m.nj_complete_public_zero(named) or m.nj_complete_grid_excludes_org(named, organization)
                            finally:
                                m.REVIEWED_NAME_CONTEXT.reset(aliases_token)
                            native_folder = root / f'nj100-native/org-{number:03}'
                            native = load(native_folder / 'capture.json')
                            packet = native['packet']
                            assert packet['query']['search'] == ein and packet['status'] == 200
                            assert m.nj_complete_public_zero(packet['data'])
                            image = (native_folder / 'native.png').read_bytes()
                            assert digest(image) == native['image_sha256']
                            browser_result = standard_browser_replay(root, folder, capture, organization, plan=plan)
                            assert m.public_status(browser_result) == 'Not Registered', vars(browser_result)
                            row['stages'].append('standard_browser_complete_name_plan_replay')
                            current.nj_validated_empty_images = {digest(image)}
                            data = {'organization_name': org['name'], 'ein': ein, 'state': 'NJ', 'status': 'Not Registered', 'success': True, 'matched_registry_name': '', 'matched_registry_identifier': '', 'source_note': 'Offline replay: exact EIN and every saved reviewed-name query completed without a qualifying record.'}
                            row['archive'] = archive_original(current, data, image, native['empty_grid_text'], SEARCH, store, out)
                            row['stages'].extend(['complete_ein_negative', 'full_saved_reviewed_name_plan', 'wrong_entity_exclusion', 'native_empty_query_binding', 'supervisor_archive', 'restart_pdf_reopen', 'original_pixel_equality'])
                            row['name_queries'] = len(plan['queries'])
                            row['outcome'] = 'pass'
                except Exception as exc:
                    row.update(outcome='fail', error=f'{type(exc).__name__}: {exc}'[:1200])
                    row['traceback'] = traceback.format_exc()[-2000:]
                row['offline_seconds'] = round(time.perf_counter() - start, 3)
                results.append(row)
                (out / 'RESULTS.json').write_text(json.dumps(results, indent=2), encoding='utf8')
                print(json.dumps({k: row[k] for k in ['number', 'ein', 'outcome', 'error', 'pending'] if k in row}), flush=True)
        finally:
            m.LAB_LOOKUP_MODE_CONTEXT.reset(mode)
    assert digest(backend_path.read_bytes())==backend_hash, 'Backend changed during replay'
    summary = {'mode': 'offline source-backed replay; not fresh live validation', 'backend_sha256':backend_hash, 'distinct_organizations': len(results), 'pass': sum(r['outcome'] == 'pass' for r in results), 'partial': sum(r['outcome'] == 'partial' for r in results), 'fail': sum(r['outcome'] == 'fail' for r in results), 'synthetic_organizations': 0, 'component_suite_passed':all(r['outcome']=='pass' for r in results), 'gate_decision':'Coverage review and additional source-condition controls determine the aggregate local gate separately.', 'limitations': ['Browser and HTTP I/O replay original captures; this is not fresh live candidate validation.', 'Signed-confirmation guards and pagination controls run separately.', 'Injected screenshot timeouts are supplemental controls, not independent real failures or additional organizations.']}
    (out / 'SUMMARY.json').write_text(json.dumps(summary, indent=2), encoding='utf8')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--source-folder', default='nj100-source')
    parser.add_argument('--native-folder', default='nj100-standalone')
    parser.add_argument('--expected-count', type=int, default=100)
    parser.add_argument('--numbers', type=int, nargs='+')
    run(parser.parse_args())
