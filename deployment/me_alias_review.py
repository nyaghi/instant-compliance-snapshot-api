"""Bind Maine's indexed DBA to its own credential and original detail heading."""
import re
from deployment.state_snapshots import me_detail_name_bound


def bound_legal_name(master, source_html, indexed_name, credential):
    text = master.sc_html_to_text(source_html)
    if not me_detail_name_bound(indexed_name, text, credential):
        return ""
    headings = re.findall(r"CHARITABLE SOLICITATIONS\s+(.*?)\s+CHARITABLE ORGANIZATION\s+"
                          r"(?:License|Pending) Number:\s*(CO\d+)\b", text, re.I | re.S)
    if len(headings) != 1 or headings[0][1].casefold() != str(credential).casefold():
        return ""
    return re.sub(r"\s+", " ", headings[0][0]).strip()


def source_continuation(text):
    return bool(re.search(r"\bTitle\s+5\b", text, re.I)
                and re.search(r"\bshall\s+not\s+expire\s+until\s+final\s+determination\b", text, re.I))


def unconfirmed_legal_identity(master, org, legal_name, indexed_name):
    def key(name):
        # The public index moves a leading article to the end. Preserve all
        # substantive legal-name words while comparing that source convention.
        value = re.sub(r"^the\s+|\s+the$", "", master.identity_name_key(name)).strip()
        return master.identity_name_key(value)

    if not legal_name or key(legal_name) == key(indexed_name):
        return False
    names = [org.organization_name, *master.known_names_for_ein(org.ein)]
    profile = master.public_profile_for_ein(org.ein).get('organization') or {}
    if master.canonical_ein_digits(str(profile.get('ein', ''))) == master.canonical_ein_digits(org.ein):
        names.append(profile.get('name', ''))
    return key(legal_name) not in {key(name) for name in names if name}


def visual_result(result):
    """Scope the existing owned-page capture; never change the public result."""
    rows = (result.get('_worker_identity_review') or {}).get('records', [])
    if (result.get('state') != 'ME' or result.get('reason_code') != 'ME_BOUND_ALIAS_IDENTITY_REVIEW'
            or len(rows) != 1 or rows[0].get('_me_bound_alias') is not True):
        return result
    row = rows[0]
    # This is the literal source standing used only to authorize its pixels.
    # The signed interpreted filing status, including uncertainty, is retained.
    return {**result, 'success': True, 'status': row['_me_source_standing'],
            'matched_registry_name': row['name'], 'matched_registry_identifier': row['identifier'],
            'source_url': row['url']}
