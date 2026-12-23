"""California public object keys and displayed entity numbers are separate."""
import re

KEY = r'(?:\d+|[A-Za-z0-9_-]{21})'


def internal_id(value):
    return isinstance(value, str) and re.fullmatch(KEY, value) is not None


def public_entity_id(entity):
    if not isinstance(entity, dict) or not internal_id(str(entity.get('id') or '')):
        return ''
    value = str(entity.get('entityId') or entity.get('id') or '')
    return value if re.fullmatch(r'\d+', value) else ''


def registration_identity(record, entity, name):
    """Bind original API relation and visible label before constructing a URL."""
    if not isinstance(record, dict): return None
    related = record.get('entityRelated') or {}
    if not isinstance(related, dict): return None
    key, owner = str(record.get('id') or ''), str(related.get('id') or '')
    if not internal_id(key) or not internal_id(owner): return None
    norm = lambda s: re.sub(r'[^a-z0-9]', '', str(s).lower())
    if isinstance(entity, dict):
        if str(entity.get('id') or '') != owner: return None
        if norm(entity.get('entityName') or entity.get('legalName') or entity.get('name')) != norm(name): return None
        displayed = public_entity_id(entity)
    else:
        # Preserve the prior numeric-source contract. Opaque keys require
        # their own selected entity and independently returned public number.
        displayed = owner if owner.isdigit() else ''
    if not displayed or norm(related.get('name')) != norm(name + ' - ' + displayed): return None
    return key, owner, displayed


def registration_url(value):
    return re.fullmatch(r'https://ca-rcf\.evokeplatform\.com(?::443)?/app/publicPortal/registrationDetails/(' + KEY + ')', str(value))
