"""Identity evidence from the beneficiary section of an original Massachusetts filing."""
import base64
import hashlib
import io
import json
import re


REASON = 'MA_STATUTORY_EXEMPTION_VERIFIED'
PORTAL = 'https://masscharities.my.site.com/FilingSearch/s/'
DOCUMENT = 'https://masscharities.my.site.com/FilingSearch/sfc/servlet.shepherd/document/download/0695e000007kE8QAAU'
# Transcription of item 2 on page 1 of the original Form 11A. The digest
# binds the transcription to the bytes. Neither an EIN nor a status is inferred here.
SHA256 = 'abdc53e95d36e7a36cdfc6be103b3d3b834c913aed1b8ceb3d8cf3584f1a89a3'
BENEFICIARY = 'Disabled American Veterans'
IRS_RETURN = 'https://apps.irs.gov/pub/epostcard/cor/310263158_201812_990O_2019103016796454.pdf'
# Form 990 cover, boxes C and D: same beneficiary and full address as item 2,
# EIN 31-0263158. This historical document establishes identity only.
IRS_SHA256 = 'ca152aee5a7d42e651e4331edb47a4947c03eed4200fbf0854e52aaad4b56d80'


def labeled_name(label):
    match = re.fullmatch(r'(.+?)\s*\(STATUTORILY EXEMPT\)', label.strip(), re.I)
    return match.group(1).strip() if match else ''


def selected_heading(text, label, account):
    return bool(re.search(re.escape(label) + r'\s+AG Account Number\s*:?\s*' + re.escape(account)
                          + r'\s+Tax ID\s+Type\b', text, re.I))


def confirm(org, candidate, record, filings, text, name_key, fetch, deadline):
    name = labeled_name(candidate['label'])
    if (not name or candidate['label'] != record['name'] or record['record_id'] != candidate['value']
            or not re.fullmatch(r'\d{6}', record['ago_account'])
            or re.sub(r'\D', '', org.ein) != '310263158'
            or record.get('application_status') != 'Accepted'
            or record.get('registry_status') not in {'Deactivated', 'Active'}
            or name_key(name) != name_key(org.organization_name) or name_key(name) != name_key(BENEFICIARY)
            or not selected_heading(text, record['name'], record['ago_account'])
            or not any(d.get('url') == DOCUMENT and d.get('year') == '2019' for d in filings['documents'])):
        return None
    try:
        raw = fetch(DOCUMENT, deadline, max_bytes=300000)
        if hashlib.sha256(raw).hexdigest() != SHA256:
            return None
        federal = fetch(IRS_RETURN, deadline, max_bytes=2000000)
        if hashlib.sha256(federal).hexdigest() == IRS_SHA256:
            return raw
    except (ValueError, OSError, TimeoutError):
        pass
    return None


def capture(run, page, record, raw):
    """Keep the selected account screen together with the source beneficiary page."""
    if not run or run.state != 'MA' or page.url != PORTAL:
        return
    from PIL import Image
    before = len(run.documents)
    run.page(page)
    for doc in run.documents[before:]:
        url, pixels, kind, text, *_ = doc
        if url == PORTAL and kind == 'image' and selected_heading(text, record['name'], record['ago_account']):
            with Image.open(io.BytesIO(raw)) as image:
                out = io.BytesIO()
                image.convert('L').save(out, format='PNG')
            run.ma_exemption_original = (hashlib.sha256(pixels).digest(), out.getvalue(),
                                         record['name'], record['ago_account'], run.ein)
            return


def select(run, documents, row):
    from deployment.state_snapshots import digits, MAX_BYTES
    saved = getattr(run, 'ma_exemption_original', None)
    if not saved or saved[2:] != (row.get('matched_registry_name'), row.get('matched_registry_identifier'),
                                  digits(row.get('ein', ''))) or row.get('status') != 'Exempt':
        return []
    for url, raw, kind, text, stamp, _ in documents:
        if url == PORTAL and kind == 'image' and hashlib.sha256(raw).digest() == saved[0]:
            pages = json.dumps([base64.b64encode(p).decode('ascii') for p in (raw, saved[1])]).encode()
            if len(pages) <= MAX_BYTES:
                return [(url, pages, 'image_pages', text, stamp, 'Selected AGO account and original Form 11A beneficiary page.')]
    return []
