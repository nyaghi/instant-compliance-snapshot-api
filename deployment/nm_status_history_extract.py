"""Keep current NM history readable beside unchanged original source pixels.

This is an explicitly labelled data extract, never a replacement screenshot or
an interpretation of registration standing. No registry requests occur here.
"""
import copy
import io
import re
from datetime import datetime
from urllib.parse import parse_qsl, urlsplit
from xml.sax.saxutils import escape


def validate(value, meta):
    from deployment.state_snapshots import digits, key
    if (not isinstance(value, dict) or value.get('schema') != 1
            or meta.get('state') != 'NM' or value.get('ein') != digits(meta.get('ein'))
            or not re.fullmatch(r'\d{9}', str(value.get('ein', '')))
            or not isinstance(value.get('name'), str) or not 1 <= len(value['name']) <= 500
            or key(value['name']) != key(meta.get('record_name', ''))
            or value.get('source_url') != meta.get('source_url')):
        raise ValueError('New Mexico history belongs to a different source record')
    source = urlsplit(value['source_url'])
    pairs = parse_qsl(source.query, keep_blank_values=True)
    if (source.scheme != 'https' or source.netloc != 'secure.nmdoj.gov'
            or source.path != '/CharitySearch/CharityDetail.aspx' or source.fragment
            or len(pairs) != 1 or pairs[0][0].casefold() != 'fein'
            or digits(pairs[0][1]) != value['ein']):
        raise ValueError('New Mexico history URL is not EIN-bound')
    text = ' '.join(str(meta.get('public_text', '')).split())
    ein = value['ein']
    if (not re.search(r'(?<!\d)' + ein[:2] + r'-?' + ein[2:] + r'(?!\d)', text)
            or key(value['name']) not in key(text)):
        raise ValueError('New Mexico history identity is absent from original source text')
    rows = value.get('history_rows')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise ValueError('Invalid New Mexico history size')
    for row in rows:
        if not isinstance(row, list) or len(row) != 3 or any(not isinstance(v, str) for v in row):
            raise ValueError('Invalid New Mexico history row')
        year, label, stamp = row
        if (year and not re.fullmatch(r'(?:19|20)\d{2}', year)) or not 1 <= len(label) <= 160:
            raise ValueError('Invalid New Mexico history fields')
        if stamp:
            datetime.strptime(stamp, '%m/%d/%Y')
        if ' '.join(' '.join(row).split()) not in text:
            raise ValueError('New Mexico history row is absent from original source text')
    return copy.deepcopy(value)


def bind(asset, record, query, evidence):
    """Only supplement the already validated, complete same-query detail."""
    from deployment.state_snapshots import digits, key
    if (record.get('state') != 'NM' or query.get('state') != 'NM'
            or query.get('operation') != 'detail' or evidence.get('complete') is not True
            or evidence.get('query') != query or evidence.get('ein') != digits(record.get('ein'))
            or query.get('identifier') != evidence.get('ein')
            or key(query.get('name', '')) != key(evidence.get('name', ''))
            or not evidence.get('history_rows')):
        return None
    value = dict(schema=1, ein=evidence['ein'], name=evidence['name'],
                 source_url=asset['source_url'], history_rows=copy.deepcopy(evidence['history_rows']))
    try:
        return validate(value, asset)
    except (ValueError, TypeError, KeyError):
        return None


def append_to_first_capture(pdf, value):
    """Extend the captured-image page; preserve all original filing pages.

The original image stays at its original scale with no overlays. A separate
labelled section below it avoids consuming the existing 100-page allowance.
"""
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle
    from pypdf import PdfReader, PdfWriter, PageObject, Transformation
    reader = PdfReader(io.BytesIO(pdf))
    first = reader.pages[0]
    width, height = float(first.mediabox.width), float(first.mediabox.height)
    body = ParagraphStyle('NMHistory', fontName='Helvetica', fontSize=9, leading=12)
    title = ParagraphStyle('NMHistoryTitle', parent=body, fontSize=13, leading=17, spaceAfter=8)
    paragraph = lambda text, style=body: Paragraph(escape(str(text)), style)
    pieces = [paragraph('New Mexico official status history — data extract', title),
        paragraph('This is a formatted extract of the complete registry response received during this check, not a screenshot. The original state-page image above is unchanged. Tax-year labels and status dates below are source fields, not inferred fiscal periods or filing deadlines.'),
        paragraph('Registry heading: ' + value['name']),
        paragraph('EIN: ' + value['ein']),
        paragraph('Official source: ' + value['source_url'])]
    rows = [['Tax year', 'Registration details', 'Status date'], *value['history_rows']]
    table = Table([[paragraph(v or 'Not shown') for v in row] for row in rows],
                  colWidths=[65, width - 205, 80])
    table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBELOW', (0, 0), (-1, 0), 0.5, '#475569'),
        ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
    pieces.append(table)
    sizes = [piece.wrap(width - 60, 14400) for piece in pieces]
    extra_height = 60 + sum(h + 8 for _, h in sizes)
    if not 0 < width <= 14400 or height + extra_height > 14400:
        raise ValueError('New Mexico history exceeds the existing page-dimension bound')
    out = io.BytesIO(); drawing = canvas.Canvas(out, pagesize=(width, extra_height), pageCompression=1)
    y = extra_height - 30
    for piece, (_, h) in zip(pieces, sizes):
        y -= h; piece.drawOn(drawing, 30, y); y -= 8
    drawing.save()
    combined = PageObject.create_blank_page(width=width, height=height + extra_height)
    combined.merge_transformed_page(first, Transformation().translate(ty=extra_height))
    combined.merge_page(PdfReader(io.BytesIO(out.getvalue())).pages[0])
    writer = PdfWriter(); writer.add_page(combined)
    for page in reader.pages[1:]:
        writer.add_page(page)
    result = io.BytesIO(); writer.write(result)
    return result.getvalue()
