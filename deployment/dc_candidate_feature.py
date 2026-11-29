"""Original DC detail pixels for records returned by a completed candidate search."""
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as BrowserError

from deployment.dc_native_capture import SOURCE, expected_record

# Read the publisher's visible field list. Duplicate labels or hidden values are
# ambiguous. Compare the same fields again after the screenshot.
READ_FIELDS = """() => {
    const panels = document.querySelectorAll('div.rbody');
    if (panels.length !== 1) return null;
    const fields = {};
    for (const label of panels[0].querySelectorAll(':scope > i')) {
        const value = label.nextSibling;
        if (value?.nodeType !== Node.TEXT_NODE || !label.getClientRects().length) return null;
        const range = document.createRange();
        range.selectNodeContents(value);
        if (!range.getBoundingClientRect().width) return null;
        const key = label.innerText.trim().replace(/:$/, '');
        if (Object.hasOwn(fields, key)) return null;
        fields[key] = value.textContent.trim();
    }
    return fields;
}"""


def retained_feature(row, hint):
    expected = expected_record(row)
    if not expected or not isinstance(hint, dict) or hint.get('complete') is not True:
        return None
    rows = hint.get('raw_rows')
    if not isinstance(rows, list) or len(rows) != hint.get('row_count'):
        return None
    matches = [r for r in rows if str(r.get('CUSTOMERNUMBER')) == expected['identifier']]
    if len(matches) != 1:
        return None
    raw = matches[0]
    object_id = raw.get('OBJECTID')
    if type(object_id) is not int or object_id <= 0:
        return None
    activity = raw.get('BUSINESSACTIVITY')
    if (activity != row.get('license_category') or str(activity).casefold() not in
            {'charitable solicitation', 'charitable exempt'}):
        return None
    name_field = 'ENTITYNAME' if raw.get('ENTITYNAME') else 'ENTITYTRADENAME'
    if raw.get(name_field) != expected['name'] or raw.get('LICENSESTATUS') != expected['raw_status']:
        return None
    end = raw.get('LICENSEENDDATE')
    if end is not None and type(end) is not int:
        return None
    try:
        day = datetime.fromtimestamp(end / 1000, ZoneInfo('America/New_York')).date().isoformat() if end is not None else ''
    except (ValueError, OverflowError, OSError):
        return None
    if day != expected['expiration']:
        return None
    fields = {'OBJECTID': str(object_id), 'CUSTOMERNUMBER': expected['identifier'],
              name_field: expected['name'], 'LICENSESTATUS': expected['raw_status'],
              'LICENSEENDDATE': str(end) if end is not None else 'null', 'BUSINESSACTIVITY': activity}
    return SOURCE + '/' + str(object_id), fields


def capture_feature(page, feature, deadline):
    url, expected = feature

    def timeout():
        return max(1, int((deadline - time.monotonic()) * 1000))

    def matches():
        values = page.evaluate(READ_FIELDS)
        return (page.url == url and isinstance(values, dict)
                and all(values.get(key) == value for key, value in expected.items()))

    original_size = page.viewport_size
    resize = isinstance(original_size, dict) and original_size["width"] > 1150
    try:
        if resize:
            page.set_viewport_size({**original_size, "width": 1150})
        response = page.goto(url, wait_until='domcontentloaded', timeout=timeout())
        if not response or response.status != 200 or not matches() or time.monotonic() >= deadline:
            return None
        start = time.perf_counter()
        pixels = page.screenshot(type='png', full_page=True, timeout=timeout())
        if not matches() or time.monotonic() >= deadline:
            return None
        return {'source_url': url, 'bytes': pixels, 'fields': expected,
                'capture_ms': round((time.perf_counter() - start) * 1000, 2),
                'note': "Original DC published business-license detail. The public extract may lag BOSS."}
    except BrowserError:
        return None
    finally:
        if resize and not page.is_closed():
            page.set_viewport_size(original_size)
