"""An accepted Arkansas row remains evidence when its standing is unresolved."""
import re
from deployment.validated_search_history import ar_results_bound


def preserves_identity(result):
    if (getattr(result, 'state', '') != 'AR'
            or getattr(result, 'status_reason', '') != 'AR_OPEN_STANDING_UNVERIFIED'
            or getattr(result, 'status', '') != 'Unable to Confirm'
            or getattr(result, 'success', True) is not False):
        return False
    row = getattr(result, '_cc_ar_open_row', None)
    query = getattr(result, '_cc_ar_open_query', '')
    if not isinstance(row, dict):
        return False
    raw = f"Type: {row.get('type', '')} | Status: {row.get('status', '')} | Registration Date: {row.get('registration_date', '')}"
    return bool(row.get('_cc_identity') in {'accept', 'accept_with_ein_caution'}
        and row.get('type', '').strip().casefold() in {'charity', 'charity registration'}
        and row.get('status', '').strip().casefold() == 'open'
        and row.get('name') and row['name'] == getattr(result, 'matched_registry_name', '')
        and not getattr(result, 'matched_registry_identifier', '')
        and raw == getattr(result, 'raw_status_text', '')
        and getattr(result, '_cc_ar_open_binding', None) == (
            re.sub(r'\D', '', result.ein), row['name'], raw, result.source_url)
        and re.fullmatch(r'\d{9}', re.sub(r'\D', '', result.ein))
        and ar_results_bound(result.source_url, query))
