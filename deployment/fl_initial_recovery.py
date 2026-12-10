"""Only pre-response transport failures qualify for FL initial-GET recovery."""
from html import unescape
import json
import time
import re
from urllib.parse import parse_qs, urlsplit


def charity_application_error(url):
    """FDACS explicitly redirects a failed Check-A-Charity request to this page."""
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return (parsed.scheme == "https" and parsed.netloc.lower() == "csapp.fdacs.gov"
            and parsed.path.casefold() == "/cspublicapp/errorpage/generalerror.aspx"
            and parse_qs(parsed.query).get("aspxerrorpath") == [
                "/CSPublicApp/CheckACharity/CheckACharity.aspx"])

_CODES = {"ERR_TIMED_OUT", "ERR_CONNECTION_TIMED_OUT", "ERR_CONNECTION_RESET",
          "ERR_CONNECTION_CLOSED", "ERR_CONNECTION_REFUSED", "ERR_EMPTY_RESPONSE"}

def initial_transport_failure(exc):
    if isinstance(exc, TimeoutError):
        return True
    if type(exc).__name__ == "TimeoutError" and type(exc).__module__.startswith("playwright."):
        return True
    match = re.search(r"net::(ERR_[A-Z0-9_]+)", str(exc))
    return bool(match and match[1] in _CODES)

def completed_empty_business_query(run, query):
    """Recognize the submitted FDACS Business Lookup form's own empty result."""
    proof = getattr(run, "fl_response_candidate", None)
    if not proof or proof.get("run_id") != run.run_id or proof.get("query") != query:
        return False
    source = proof["html"]
    inputs = re.findall(r'<input\b[^>]*\bid="cpMainContent_BusinessNameTb"[^>]*>', source, re.I)
    if len(inputs) != 1 or re.search(r'captcha|verify you are human|access denied', source, re.I):
        return False
    echoed = re.search(r'\bvalue="([^"]*)"', inputs[0], re.I)
    no_result = re.search(
        r'<span\b[^>]*\bid="cpMainContent_NoResultLb"[^>]*>'
        r'\s*No results found for the search criteria specified\.\s*</span>', source, re.I)
    return bool(echoed and unescape(echoed[1]) == query and no_result)


def echoed_field(source, field, value):
    inputs = re.findall(r'<input\b[^>]*\bid="' + field + r'"[^>]*>', source, re.I)
    if len(inputs) != 1:
        return False
    echoed = re.search(r'\bvalue="([^"]*)"', inputs[0], re.I)
    return bool(echoed and unescape(echoed[1]).strip().casefold() == value.strip().casefold())


def broad_lookup_office(master, run, query, source, deadline=None):
    if (not run or not getattr(run, "semantic_history_scope", False)
            or not re.search(r"</html>\s*$", source, re.I)
            or not echoed_field(source, "cpMainContent_BusinessNameTb", query)
            or master.complete_name_identity_key(query) != master.complete_name_identity_key(run.name)):
        return None
    counts = re.findall(r"Records Found\s*:\s*(\d+)", master.html_to_text(source))
    if len(counts) != 1 or int(counts[0]) <= 20:
        return None
    profile = (master.PUBLIC_PROFILE_CACHE.get(run.ein) or
               master.SALES_PROFILE_CONTEXT.get().get(run.ein) or {}).get("organization") or {}
    if (not profile and deadline is not None and time.monotonic() + 1 < deadline
            and not getattr(run, "fl_office_profile_attempted", False)
            and re.fullmatch(r"[0-9]{9}", run.ein)):
        run.fl_office_profile_attempted = True
        try:
            payload = json.loads(master.identity_fetch(
                f"https://projects.propublica.org/nonprofits/api/v2/organizations/{run.ein}.json",
                min(deadline, time.monotonic() + 2), max_bytes=2_000_000))
            profile = payload.get("organization") if isinstance(payload, dict) else None
            if not isinstance(profile, dict):
                return None
        except (OSError, ValueError, TimeoutError):
            return None
    city = str(profile.get("city") or "").strip()
    state = str(profile.get("state") or "").strip().upper()
    if (master.canonical_ein_digits(str(profile.get("ein") or "")) == run.ein
            and master.complete_name_identity_key(profile.get("name") or "") == master.complete_name_identity_key(query)
            and 1 <= len(city) <= 60 and re.fullmatch(r"[A-Z]{2}", state)):
        return city, state
    return None


def exact_office_card(master, source, query, office):
    city, state = office
    if not (echoed_field(source, "cpMainContent_txtCity", city)
            and echoed_field(source, "cpMainContent_BusinessNameTb", query)):
        return []
    rows = master.fl_business_candidate_rows(source)
    if len(rows) != 1:
        return []
    name = rows[0]["business_evidence"]["name"]
    prefix = f"Business Name {name}, {city}, {state} License/Registration Number "
    if (master.complete_name_identity_key(name) == master.complete_name_identity_key(query)
            and rows[0]["text"].casefold().startswith(prefix.casefold())):
        return rows
    return []
