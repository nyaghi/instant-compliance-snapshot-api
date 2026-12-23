"""Official registration fields alongside unchanged California source images."""
import copy
import io
import re
from deployment.ca_record_identity import internal_id
from datetime import date
from xml.sax.saxutils import escape

FIELDS = ('registrationNumber', 'registrationType', 'registrationStatus',
          'reportingStatus', 'complianceStatus', 'currentExpirationDate', 'initialRegistrationDate')


def validate(value, meta):
    norm = lambda s: re.sub(r'[^a-z0-9]', '', str(s).lower())
    if (not isinstance(value, dict) or meta['state'] != 'CA'
        or value.get('ein') != meta['ein'] or not re.fullmatch(r'\d{9}', value.get('ein', ''))
        or norm(value.get('name')) != norm(meta['record_name'])
        or not isinstance(value.get('name'), str) or not 1 <= len(value['name']) <= 500
        or not internal_id(value.get('entity_id', ''))
        or not internal_id(value.get('record_id', ''))):
        raise ValueError('California extract identity differs from selected original')
    fields = value.get('fields')
    if (not isinstance(fields, dict) or set(fields) != set(FIELDS)
        or fields['registrationNumber'] != meta['identifier']
        or fields['registrationType'] != 'Charitable Organization'):
        raise ValueError('California extract registration differs from selected original')
    for key, field in fields.items():
        if field is None: continue
        if key == 'complianceStatus' and isinstance(field, list):
            if len(field) > 10 or any(not isinstance(s, str) or len(s) > 100 for s in field):
                raise ValueError('Invalid California compliance fields')
        elif not isinstance(field, str) or len(field) > 500:
            raise ValueError('Invalid California registration field')
    for key in ('currentExpirationDate', 'initialRegistrationDate'):
        if fields[key]: date.fromisoformat(fields[key])
    if meta.get('source_url') and meta['source_url'] != (
        'https://ca-rcf.evokeplatform.com/app/publicPortal/registrationDetails/' + value['record_id']):
        raise ValueError('California extract belongs to a different source record')
    return value


def remember(run, result, record, entity):
    if run is None or run.state != 'CA' or not isinstance(entity, dict): return
    norm = lambda s: re.sub(r'[^a-z0-9]', '', str(s).lower())
    name = entity.get('entityName') or entity.get('legalName') or entity.get('name') or ''
    ein = re.sub(r'\D', '', str(entity.get('fein') or ''))
    related = record.get('entityRelated') or {}
    if (not ein or ein != run.ein or norm(name) != norm(result.matched_registry_name)
        or str(related.get('id')) != str(entity.get('id'))
        or str(record.get('registrationNumber')) != str(result.matched_registry_identifier)):
        return
    value = dict(ein=ein, name=name, entity_id=str(entity['id']), record_id=str(record['id']),
                 fields={key: copy.deepcopy(record.get(key)) for key in FIELDS})
    try: validate(value, dict(state='CA', ein=run.ein, identifier=result.matched_registry_identifier,
                             record_name=result.matched_registry_name,
                             source_url=run.source_detail_hints[str(result.matched_registry_identifier)]['url']))
    except (ValueError, TypeError): return
    run.source_detail_hints[str(result.matched_registry_identifier)]['registration_extract'] = value


def extract(run, row, url, text):
    if (row.get('state') != 'CA' or re.sub(r'\D', '', str(row.get('ein') or '')) != run.ein
        or 'Current Expiration Date' in text): return None
    number = str(row.get('matched_registry_identifier') or row.get('identifier') or '')
    hint = run.source_detail_hints.get(number, {})
    value = hint.get('registration_extract')
    if (not value or url != hint.get('url') or not value['fields'].get('currentExpirationDate')
        or not re.search(r'Registration Number\s+' + re.escape(number) + r'(?!\w)', text)):
        return None
    name = row.get('matched_registry_name') or row.get('name') or ''
    try: validate(value, dict(state='CA', ein=run.ein, identifier=number, record_name=name))
    except (ValueError, TypeError): return None
    return copy.deepcopy(value)


def append(pdf, value):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from pypdf import PdfReader, PdfWriter
    styles = getSampleStyleSheet()
    paragraph = lambda s: Paragraph(escape(str(s)), styles['BodyText'])
    rows = [('Organization', value['name']), ('EIN', value['ein'])]
    for key in FIELDS:
        field = value['fields'][key]
        shown = '; '.join(field) if isinstance(field, list) else field
        rows.append((key, shown if shown else 'Not supplied'))
    table = Table([[paragraph(a), paragraph(b)] for a, b in rows], colWidths=[190, 330])
    table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F1F5F9')),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=(612, 792), leftMargin=46, rightMargin=46).build([
        Paragraph('California official registration — data extract', styles['Heading1']),
        paragraph('This is a formatted extract of official registry data returned during this check, not a screenshot. The preceding pages preserve the original state website view. That panel does not display Current Expiration Date.'),
        Spacer(1, 16), table, Spacer(1, 16),
        paragraph('Official source: https://ca-rcf.evokeplatform.com/api/data/objects/registrations/instances'),
        paragraph('Entity ID: ' + value['entity_id'] + '; registration record ID: ' + value['record_id'])])
    writer = PdfWriter()
    for source in (pdf, out.getvalue()):
        for page in PdfReader(io.BytesIO(source)).pages: writer.add_page(page)
    merged = io.BytesIO(); writer.write(merged); return merged.getvalue()
