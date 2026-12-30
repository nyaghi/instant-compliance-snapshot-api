"""Bind the public Oklahoma search and its evidence to one staging lookup."""
from datetime import datetime
import base64
import hashlib
import re
import json
import time
import uuid
import zlib

from deployment import ok_verified_filing, search_history
from deployment.ok_source import SEARCH_URL


class FilingIdentityReview(ValueError):
    """Completed state searches produced plausible identities requiring review."""


def review_choices(master, scope, outcome, review, *, store=None):
    """Create a signed identity decision from the validated first-page candidates."""
    candidates = getattr(review, "candidates", ())
    if not candidates:
        return None
    row = dict(state="OK", ein=scope["ein"], organization_name=scope["name"],
               success=False, status="Unable to Confirm", reason_code="OK_FILING_IDENTITY_REVIEW",
               status_reason="OK_FILING_IDENTITY_REVIEW", source_url=SEARCH_URL,
               comments=str(review), source_note=str(review))
    row = attach_receipts(scope, outcome["receipts"], row, store=store)
    records = []
    # A choice can contain up to three original certificates. Preserve the
    # existing 20-second document ceiling for the whole candidate set rather
    # than exhausting an eight-second shared allowance after its first record.
    deadline = time.monotonic() + 20
    for identifier, name, detail in candidates:
        url = ok_verified_filing.DETAIL_URL + identifier
        record = dict(name=name, identifier=identifier, url=url, _identity_outcome="possible",
                      status="Unable to Confirm")
        match = master.score_candidate(scope["name"], scope["ein"],
            dict(name=name, ein=detail.get("ein", "") if detail else ""))
        record["match"] = dict(match, score=min(100, max(0, match["score"])))
        if detail:
            if detail.get("ein") and str(detail["ein"]).replace("-", "") != scope["ein"]:
                continue
            record.update(location=str(detail.get("address") or "")[:500],
                          raw_status=str(detail.get("status") or "")[:100])
            try:
                # Interpret only captured originals here. Never launch another registry search for a card.
                def unavailable(number):
                    raise ok_verified_filing.CertificateUnavailable("The original was not captured.")
                result = ok_verified_filing.recover(master, dict(scope, identifier=identifier,
                    verified_record_name=name), detail, fetch=unavailable, store=store, deadline=deadline)
                record.update(status=result["status"], evidence_url=result.get("evidence_url", ""),
                              expiration=result.get("computed_due_date", ""))
            except (ValueError, OSError, ok_verified_filing.PdfReadError):
                pass
            if not record.get("evidence_url"):
                # A missing certificate interpretation must not discard the
                # original, query-bound detail image used for identity review.
                try:
                    import base64
                    from deployment import state_snapshots as ss
                    image = detail.get("image")
                    if (detail.get("identifier") != identifier or detail.get("url") != url
                            or filing_name_key(str(detail.get("name", ""))) != filing_name_key(name)
                            or not isinstance(image,str) or not 0 < len(image) <= 3000000):
                        raise ValueError("Oklahoma candidate original is not bound to this record.")
                    asset = ss.asset_for(base64.b64decode(image,validate=True),kind="image",state="OK",
                        ein=scope["ein"],run_id=scope["id"],source_url=url,identifier=identifier,record_name=name)
                    ref = ss.archive(asset,state="OK",ein=scope["ein"],run_id=scope["id"],store=store)
                    record["evidence_url"] = ref["url"]
                except (ValueError, OSError, TypeError, RuntimeError):
                    pass
        records.append(record)
    master.attach_identity_review(row, dict(records=records, exclusive=True,
        search_complete=(outcome.get("phase")=="complete" and len(outcome["receipts"])==len(scope["terms"])
                         and all(not r["paged"] for r in outcome["receipts"]))))
    return row


def certificate_review(master, scope, outcome, result, *, store=None):
    """Offer the already validated filing after the final certificate retry."""
    if result.get("reason_code") != "OK_CERTIFICATE_READ_INCOMPLETE":
        return result
    identifier = result.get("matched_registry_identifier", "")
    name = result.get("matched_registry_name")
    certificate = result.get("source_url", "")
    if not (re.fullmatch(r"[0-9]{1,20}", identifier) and name and
            re.fullmatch(r"https://business\.sos\.ok\.gov/CharityDocs/[0-9]{1,16}\.pdf", certificate)):
        return result
    details = [outcome.get("detail")] if outcome.get("phase") == "detail" else outcome.get("candidate_details", [])
    selected = next((d for d in details if isinstance(d, dict) and d.get("identifier") == identifier
                     and d.get("url") == ok_verified_filing.DETAIL_URL + identifier and d.get("name") == name), None)
    if selected is None:
        return result
    row = dict(result, reason_code="OK_CERTIFICATE_IDENTITY_REVIEW", certificate_url=certificate)
    candidate = dict(identifier=identifier, name=name, url=selected["url"], location=selected.get("address") or "",
                     ein=selected.get("ein") or "", evidence_url=result.get("evidence_url", ""),
                     status="Unable to Confirm", _identity_outcome="possible")
    master.attach_identity_review(row, dict(records=[candidate], owner=scope["owner"], search_complete=False))
    if not row.get("identity_review"):
        return result
    from deployment.identity_evidence import bind
    return bind(master, attach_receipts(scope, outcome["receipts"], row, store=store))


def regional_university_variant(name, known_names):
    """A geographic modifier identifies a different university in an otherwise exact title."""
    words = re.findall(r"[a-z0-9]+", name.lower())
    for i, word in enumerate(words):
        if word in {"north", "south", "east", "west", "central", "northern", "southern", "eastern", "western"}:
            if words[max(0,i-2):i] == ["university", "of"] and filing_identity_key(
                    " ".join(words[:i] + words[i+1:])) in known_names:
                return True
    return False


def incomplete_identity(scope, detail, error, *, candidates=None):
    note = (f"Oklahoma returned filing {detail['identifier']} for {detail['name']}. "
            f"Its identity is unconfirmed because the state document could not be read: {error}")
    review = FilingIdentityReview(note + " Confirming identity does not verify the unavailable certificate or filing deadline.")
    review.candidates = candidates or [(detail["identifier"], detail["name"], detail)]
    raise review


def filing_name_key(name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    if len(words) >= 3 and words[-1] in {"inc", "incorporated"}:
        words.pop()
    return "".join(words)


def filing_identity_key(name):
    # Ignore a detachable article on multiword legal names only. Keep the
    # original terms for searching, and bind detail to the exact returned row.
    words = re.findall(r"[a-z0-9]+", name.lower())
    if len(words) >= 3 and words[-1] in {"inc", "incorporated"}:
        words.pop()
    if len(words) >= 3 and words[0] == "the":
        words.pop(0)
    elif len(words) >= 3 and words[-1] == "the":
        words.pop()
    return "".join(words)


def current_filing_rows(rows):
    """Bind duplicate source names to their filing's explicit legal name in use."""
    grouped = {}
    for row in rows:
        grouped.setdefault(row["id"], []).append(row)
    selected = {}
    for identifier, variants in grouped.items():
        current = {filing_identity_key(row["name"]): row for row in variants
                   if row.get("legalNameStatus") == "legal in use"}
        if len(current) > 1:
            raise ValueError("Oklahoma returned conflicting legal names in use for one filing.")
        # Older captures may omit the name-status column. Preserve their strict
        # detail-name check; a former name alone does not supply a current name.
        selected[identifier] = variants[-1]
        if current and all(row.get("legalNameStatus") in {"legal in use", "legal former"}
                           for row in variants):
            selected[identifier] = next(iter(current.values()))
    return selected


def verified_former_name(selected, detail):
    """The selected filing's own source history must bind both exact names."""
    if (selected.get("legalNameStatus") != "legal former"
            or not isinstance(detail.get("name"), str)
            or detail.get("identifier") != selected["id"]
            or detail.get("url") != ok_verified_filing.DETAIL_URL + selected["id"]):
        return False
    history = detail.get("name_history")
    if not isinstance(history, list) or not 1 <= len(history) <= 200:
        return False
    if any(not isinstance(row, dict) or any(not isinstance(row.get(k), str)
            or not row[k].strip() or len(row[k]) > 500 for k in ("name", "type", "status", "date"))
           for row in history):
        return False
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    current = [r for r in history if r["type"].lower() == "legal" and r["status"].lower() == "in use"]
    return (bool(current) and all(norm(r["name"]) == norm(detail["name"]) for r in current)
            and any(r["type"].lower() == "legal" and r["status"].lower() == "former"
                    and norm(r["name"]) == norm(selected["name"]) for r in history))


US_STATES = frozenset("""Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|District of Columbia|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming""".split("|"))


def distinct_registry_names(selected, rivals, reviewed_names):
    """Recognize differing jurisdiction labels or different organization types on exact-name results."""
    def words(name):
        tokens = re.findall(r"[a-z0-9]+", name.casefold())
        if tokens[:1] == ["the"]:
            tokens.pop(0)
        if tokens[-1:] in (["inc"], ["incorporated"]):
            tokens.pop()
        return tokens
    def distinct(candidate):
        other = words(candidate)
        common = 0
        for left, right in zip(target, other):
            if left != right:
                break
            common += 1
        if common >= 2 and target[common-1] == "of" and target[common:] == ["america"]:
            return " ".join(other[common:]).title() in US_STATES
        types = {"foundation", "coalition", "society", "association", "institute", "organization"}
        # A prefix such as Y-ME may precede the same distinctive root.
        for i in range(len(other)):
            root = target[:-1]
            pos = i + len(root)
            if (len(root) >= 2 and other[i:pos] == root and pos < len(other)
                    and target[-1] in types and other[pos] in types and other[pos] != target[-1]):
                return True
        return False
    target = words(selected)
    known = {filing_identity_key(n) for n in reviewed_names}
    return bool(target and rivals) and all(filing_identity_key(r["name"]) not in known
                                           and distinct(r["name"]) for r in rivals)


def first_page_terms(plan, legal_name, reviewed_names):
    """Spend the three existing searches on specific, distinct terms where available."""
    generic = {"college", "university", "school", "foundation", "fund", "institute",
               "institution", "hospital", "ministries", "association", "society",
               "corporation", "incorporated", "inc"}
    distinct = {}
    for term in plan:
        key = "".join(char for char in term.casefold() if char.isalnum())
        if key:
            distinct.setdefault(key, term)
    terms = list(distinct.values())
    selected, remaining = terms[:3], terms[3:]
    # Some reviewed directory names begin with a surname followed by a comma.
    # Use that existing planned keyword ahead of a second spelling differing
    # only in the legal suffix. Preserve the original legal-name search.
    legal_words = set(re.findall(r"[a-z0-9]+", legal_name.casefold()))
    leading = {name.partition(",")[0].strip().casefold() for name in reviewed_names if "," in name}
    for i in range(1, len(selected)):
        term = selected[i]
        if term.casefold() in generic:
            replacement = next((v for v in remaining if v.casefold() not in generic
                                and legal_words.intersection(re.findall(r"[a-z0-9]+", v.casefold())) - generic), None)
        elif filing_name_key(term) in {filing_name_key(v) for v in selected[:i]}:
            replacement = next((v for v in remaining if len(v) >= 4
                                and v.casefold() in (leading & legal_words) - generic), None)
        else:
            continue
        if replacement:
            selected[i] = replacement
            remaining.remove(replacement)
    return selected


def cached_office(master, ein):
    packet = master.PUBLIC_PROFILE_CACHE.get(ein) or master.SALES_PROFILE_CONTEXT.get().get(ein) or {}
    org = packet.get("organization") or {}
    if str(org.get("ein", "")) != ein:
        return {}
    return {key: str(org.get(key) or "") for key in ("ein", "name", "address", "city", "state", "zipcode")}


def confirms_competing_name(master, scope, detail, rivals):
    # A second exact reviewed name requires comparing both records.
    keys = {filing_name_key(n) for n in [scope["name"], *scope["alternate_names"]]}
    if any(filing_name_key(item["name"]) in keys for item in rivals):
        return False
    visible_ein = str(detail.get("ein") or "").strip()
    if visible_ein:
        return bool(re.fullmatch(r"[0-9]{2}-?[0-9]{7}", visible_ein) and visible_ein.replace("-", "") == scope["ein"])
    office = scope.get("office") or cached_office(master, scope["ein"])
    if office.get("ein") != scope["ein"] or filing_name_key(office.get("name", "")) != filing_name_key(detail["name"]):
        return False
    # Accept only the complete organization address, including unit if present.
    addr = str(detail.get("address") or "").strip()
    match = re.fullmatch(r"(.+?),\s*([^,]+?),\s*([A-Z]{2})[ ,]+(\d{5})(?:-\d{4})?(?:,\s*USA)?", addr, re.I)
    if not match or not re.fullmatch(r"\d{5}(?:-\d{4})?", office["zipcode"]):
        return False
    street, city, state, postal = match.groups()
    return (bool(re.match(r"\d+\s+\S", street)) and
            master.registry_street_key(street) == master.registry_street_key(office["address"]) and
            city.strip().casefold() == office["city"].strip().casefold() and
            state.upper() == office["state"].upper() and postal == office["zipcode"][:5])


def corroborated_mailing_address(master, scope, detail):
    """For an active duplicate account with a PO box, compare the complete same-EIN mailing address."""
    from urllib.parse import urlencode
    import json
    parsed = re.fullmatch(r"P\.?\s*O\.?\s+BOX\s+(\d+),\s*([^,]+),\s*([A-Z]{2})[ ,]+(\d{5})(?:-\d{4})?(?:,\s*USA)?",
                          str(detail.get("address") or "").strip(), re.I)
    if not parsed:
        return False
    box, city, region, postal = parsed.groups()
    ein = scope["ein"]
    if not re.fullmatch(r"\d{9}", ein):
        return False
    query = urlencode({"$where": "fein='" + master.format_ein(ein) + "'", "$limit":"100",
                       "$select":"fein,name,mailingaddress,mailingaddress2,mailingcity,mailingstate,mailingzipcode"})
    try:
        rows = json.loads(master.identity_fetch("https://data.colorado.gov/resource/37wu-kn3g.json?" + query,
                                                time.monotonic() + 4, request_timeout=4))
    except (ValueError, OSError, TimeoutError):
        return False
    if not isinstance(rows, list):
        return False
    return any(isinstance(r, dict) and str(r.get("fein","")).replace("-", "") == ein
               and filing_identity_key(str(r.get("name") or "")) == filing_identity_key(detail["name"])
               and re.fullmatch(r"P\.?\s*O\.?\s+BOX\s+" + box, str(r.get("mailingaddress") or "").strip(), re.I)
               and not str(r.get("mailingaddress2") or "").strip()
               and str(r.get("mailingcity") or "").strip().casefold() == city.strip().casefold()
               and str(r.get("mailingstate") or "").strip().upper() == region.upper()
               and re.fullmatch(postal + r"(?:-\d{4})?", str(r.get("mailingzipcode") or "").strip())
               for r in rows)


def matching_filing_office(master, scope, detail, deadline):
    """Compare one full state filing name and office with sources retrieved by EIN."""
    name = filing_identity_key(detail["name"])
    if (not name or detail.get("ein") or time.monotonic() >= deadline or
            name not in {filing_identity_key(v) for v in [scope["name"], *scope["alternate_names"]]}):
        return False
    ein = scope["ein"]
    cached = master.identity_cached_source_result("CO", ein)
    if cached is None:
        if not detail.get("source_originals"):
            return False
        try:
            cached = master.identity_co_names(ein, min(deadline, time.monotonic()+4), request_timeout=4)
        except (OSError, ValueError, TimeoutError):
            return False
    offices = [r for r in cached.get("organization_records", []) if
               r.get("ein") == ein and r.get("address_role") == "organization" and
               name in {filing_identity_key(v) for v in r.get("names", [])} and
               all(isinstance(r.get(k), str) and r[k].strip() for k in ("street","city","state","postal_code"))
               and re.fullmatch(r"\d{5}(?:-\d{4})?", r["postal_code"])]
    for row in offices:
        profile = dict(ein=ein, name=detail["name"], address=row["street"], city=row["city"],
                       state=row["state"], zipcode=row["postal_code"])
        if confirms_competing_name(master, dict(scope, office=profile), detail, []):
            return True
    return bool(detail.get("source_originals") and
                ok_verified_filing.application_office(master, scope, detail, offices, deadline))


def start(master, payload, owner):
    name = payload.get("organization_name")
    ein = payload.get("ein")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 300 or not isinstance(ein, str) or not re.fullmatch(r"\d{2}-?\d{7}", ein):
        raise ValueError("An organization name and nine-digit EIN are required.")
    ein = master.canonical_ein_digits(ein)
    names = master.normalize_reviewed_names(payload.get("alternate_names", []), ein)
    ctx = master.REVIEWED_NAME_CONTEXT.set({ein: tuple(names)})
    try:
        plan = master.ok_search_plan(master.checker.Organization(name.strip(), ein))
    finally:
        master.REVIEWED_NAME_CONTEXT.reset(ctx)
    # Keep the established query ranking. Spacing and punctuation variants
    # of the same name do not earn another first-page search.
    terms = first_page_terms(plan, name, names)
    if not 1 <= len(terms) <= 40 or any(not term.strip() or len(term) > 300 for term in terms):
        raise ValueError("The Oklahoma search terms exceed the supported form limits.")
    ident, now = str(uuid.uuid4()), time.time()
    scope = dict(kind="ok-first-pass-v1", id=ident, owner=owner, ein=ein, name=name.strip(),
                 terms=terms, alternate_names=names, issued=now, expires=now+600, version=master.APP_VERSION,
                 first_page_limit=3)
    office = cached_office(master, ein)
    if office:
        scope["office"] = office
    # A same-EIN public profile may carry the registry legal name. Only use
    # it as an alias hint when discovery independently included that name.
    registry_name = office.get("name", "")
    if (registry_name and filing_identity_key(registry_name) != filing_identity_key(name)
            and any(filing_identity_key(alias) == filing_identity_key(registry_name) for alias in names)):
        scope["registry_name"] = registry_name
    return dict(id=ident, terms=terms, source_keys=ok_verified_filing.enrolled_source_keys(), registry_name=scope.get("registry_name", ""), token=master.identity_review_pack(scope),
                recovery_token=master.identity_review_pack(dict(scope,kind="ok-verified-filing-v1",identifier="")))


def partial_search(scope, outcome, store):
    """Archive completed term observations separately from the interrupted term."""
    pages, terms = outcome.get("pages"), scope["terms"]
    submitted, reason = outcome.get("submitted"), outcome.get("reason")
    if (not isinstance(pages, list) or len(pages) >= len(terms)
            or type(submitted) is not bool or reason not in ("deadline", "verification")
            or outcome.get("term") != terms[len(pages)] or not (pages or submitted)):
        raise ValueError("Invalid Oklahoma partial search coverage.")
    now = time.time()
    record = dict(state="OK", purpose="registration", organization_name=scope["name"], ein=scope["ein"],
                  issued=scope["issued"], source_archive_run_id=scope["id"].replace("-", ""),
                  alternate_names=scope["alternate_names"], completed=[])
    for i, page in enumerate(pages):
        if not isinstance(page, dict) or page.get("term") != terms[i] or page.get("phase") not in ("rows", "empty"):
            raise ValueError("The observed Oklahoma page differs from the planned query.")
        pending = dict(query_id=str(i + 1), query=dict(state="OK", operation="search", name=terms[i]))
        evidence = {"rows": []} if page["phase"] == "empty" else {}
        entry = {**pending, **search_history.complete_receipt(record, pending, evidence, now)}
        if "count" in page:
            count = page["count"]
            if type(count) is not int or not 0 <= count <= 200 or (count == 0) != (page["phase"] == "empty"):
                raise ValueError("The observed Oklahoma result count is inconsistent.")
            entry["search_receipt"]["returned_rows"] = count
        record["completed"].append(entry)
    term = terms[len(pages)]
    if submitted:
        qid = str(len(pages) + 1)
        record["pending"] = dict(query_id=qid, query=dict(state="OK", operation="search", name=term))
        search_history.failed_receipt(record, dict(query_id=qid, reason="OK_" + reason.upper()), now)
    comments = ("Oklahoma returned results for " + " / ".join(terms[:len(pages)]) + ". ") if pages else ""
    comments += ("Search was attempted for " if submitted else "Search was not submitted for ") + term + ". "
    comments += ("The registry was still requesting verification." if reason == "verification"
                 else "The shared search time expired.") + " Registration remains unconfirmed."
    result = dict(state="OK", ein=scope["ein"], organization_name=scope["name"], status="Unable to Confirm",
                  success=False, reason_code="OK_SEARCH_INCOMPLETE", status_reason="OK_SEARCH_INCOMPLETE",
                  source_url=SEARCH_URL, comments=comments, source_note=comments)
    if reason == "verification":
        # Partial coverage must retain the same source-access classification as
        # verification before any completed page. It proves no filing status.
        result.update(status="Site Not Reachable", source_availability={
            "schema": 1, "kind": "source_error", "signal": "OK_SEARCH_VERIFICATION_PENDING",
            "terminal": False, "prior_status": "Unable to Confirm"})
    return search_history.attach(record, result, store=store, now=now)


def pagination_complete(receipt, scope):
    """Require every native result page in order; legacy first pages stay partial."""
    if 'pagination_schema' not in receipt:
        return not receipt['paged']
    pages=receipt.get('pages')
    if receipt['pagination_schema']!=1 or receipt['paged'] is not True or not isinstance(pages,list) or not 1<=len(pages)<=40:
        raise ValueError('Oklahoma pagination proof is incomplete.')
    flattened=[];last_time=scope['issued']-5
    for index,page in enumerate(pages,1):
        if (not isinstance(page,dict) or page.get('index')!=index or page.get('url')!=SEARCH_URL
                or type(page.get('has_next')) is not bool or not isinstance(page.get('rows'),list)
                or not 1<=len(page['rows'])<=15 or type(page.get('observed_at')) not in (int,float)
                or not last_time<=page['observed_at']<=min(time.time()+5,scope.get('expires',scope['issued']+600))
                or page.get('next_page')!=(index+1 if page['has_next'] else None)
                or index<len(pages) and (not page['has_next'] or len(page['rows'])!=15)):
            raise ValueError('Oklahoma result-page order or provenance changed.')
        flattened.extend(page['rows']);last_time=page['observed_at']
    # Different solicitor/employer rows may legitimately share an identifier
    # and name. Reject repeated whole pages, not legitimate source rows.
    if flattened!=receipt['rows'] or len({json.dumps(p['rows'],sort_keys=True) for p in pages})!=len(pages):
        raise ValueError('Oklahoma result pages are repeated or incomplete.')
    return pages[-1]['has_next'] is False


def finish(master, scope, outcome, *, store=None):
    if scope.get("kind") != "ok-first-pass-v1" or not isinstance(outcome, dict):
        raise ValueError("Invalid Oklahoma search.")
    if outcome.get("phase") == "partial":
        return partial_search(scope, outcome, store)
    receipts = outcome.get("receipts")
    if not isinstance(receipts, list) or not 1 <= len(receipts) <= len(scope["terms"]):
        raise ValueError("The completed Oklahoma searches are missing.")
    def norm(value):
        return re.sub(r"[^a-z0-9]", "", value.lower())
    matched = []
    for i, row in enumerate(receipts):
        if not isinstance(row, dict) or row.get("term") != scope["terms"][i] or type(row.get("paged")) is not bool or type(row.get("assisted")) is not bool:
            raise ValueError("The returned Oklahoma search differs from the submitted query.")
        rows = row.get("rows")
        if not isinstance(rows, list) or len(rows)>(600 if row.get('pagination_schema')==1 else 200) or row.get("phase") != ("rows" if rows else "empty"):
            raise ValueError("Oklahoma did not confirm a complete search response.")
        pagination_complete(row,scope)
        for item in rows:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not 1<=len(item["name"].strip())<=500 or not re.fullmatch(r"\d{1,20}", str(item.get("id",""))):
                raise ValueError("An Oklahoma result row is incomplete.")
            if any(k in item and (not isinstance(item[k],str) or len(item[k])>limit)
                   for k,limit in [('entityType',100),('relatedParty',1000)]):
                raise ValueError('An Oklahoma source row qualifier is incomplete.')
            if filing_identity_key(item["name"]) == filing_identity_key(scope.get("registry_name") or scope["name"]):
                matched.append((i,item))
    if outcome.get("phase") == "detail":
        detail = outcome.get("detail")
        if not isinstance(detail, dict) or not isinstance(detail.get("name"), str):
            raise ValueError("The selected Oklahoma detail is incomplete.")
        former_ids = set()
        if len(matched) > 1 and all(index == len(receipts)-1 for index, _ in matched):
            current_names = [item for _, item in matched if item.get("legalNameStatus") == "legal in use"]
            former = [item for _, item in matched if item.get("legalNameStatus") == "legal former"]
            if len(current_names) == 1 and len(former) + 1 == len(matched):
                # Oklahoma may show the same filing twice under its current
                # and former legal names. Only a different ID is a rival.
                former_ids = {item["id"] for item in former} - {current_names[0]["id"]}
                matched = [(len(receipts)-1, current_names[0])]
        if len(matched) != 1 or (matched[0][0], matched[0][1]["id"]) != (len(receipts)-1, detail.get("identifier")):
            raise ValueError("The filing is not the unique matching record in the completed Oklahoma search.")
        selected = matched[0][1]
        former_name = norm(selected["name"]) != norm(detail["name"])
        if former_name and not verified_former_name(selected, detail):
            raise ValueError("The filing detail name differs from the selected Oklahoma search row.")
        # Oklahoma's established matching policy inspects page one. A unique full name
        # can identify a candidate there. Nearby identities still require review.
        ctx = master.REVIEWED_NAME_CONTEXT.set({scope["ein"]: tuple(scope["alternate_names"])})
        try:
            if not norm(scope["name"]):
                raise ValueError("The Oklahoma name does not establish this filing identity.")
            if ((former_name or not scope.get("registry_name")) and
                    not master.registry_name_is_safe_for_org(detail["name"],scope["name"],scope["ein"])):
                if former_name:
                    review = FilingIdentityReview("Oklahoma links the former name to this filing, but its current legal name requires identity confirmation.")
                    review.candidates = [(detail["identifier"], detail["name"], detail)]
                    raise review
                raise ValueError("The Oklahoma name does not establish this filing identity.")
            # A signed alias hint is the legal name from the same-EIN profile.
            # A former-name link alone never supplies a new reviewed alias.
            # The current name still passes shared identity checks above.
            # Check any displayed EIN even when no competing filing was returned.
            visible = str(detail.get("ein") or "").strip()
            if visible and (not re.fullmatch(r"[0-9]{2}-?[0-9]{7}", visible)
                            or visible.replace("-", "") != scope["ein"]):
                raise FilingIdentityReview("The EIN on the selected Oklahoma record does not confirm the requested organization.")
            rivals = [item for receipt in receipts for item in receipt["rows"]
                      if item["id"] != detail["identifier"]
                      and not (item["id"] in former_ids and item.get("legalNameStatus") == "legal former"
                               and filing_identity_key(item["name"]) == filing_identity_key(scope["name"]))
                      and master.registry_name_is_safe_for_org(item["name"],scope["name"],scope["ein"])]
            corroboration = ""
            distinct_names = False
            if rivals and not confirms_competing_name(master, scope, detail, rivals):
                # A national organization can share a search page with its
                # local chapter or foundation. Check the selected filing itself
                # before asking the user. An exact rival still needs comparison.
                target_names = {filing_identity_key(n) for n in [scope["name"], *scope["alternate_names"]]}
                distinct_names = (filing_identity_key(detail["name"]) == filing_identity_key(scope.get("registry_name") or scope["name"])
                                  and distinct_registry_names(detail["name"], rivals, [scope["name"], *scope["alternate_names"]]))
                if (not distinct_names and detail.get("rows") and scope.get("id") and
                        not any(filing_identity_key(r["name"]) in target_names for r in rivals)):
                    try:
                        limit = time.monotonic()+12
                        if matching_filing_office(master, scope, detail, limit):
                            corroboration = "the full legal name and organization address verified for the requested EIN"
                            tax_id, source = None, ""
                        else:
                            tax_id, source = ok_verified_filing.filing_tax_id(master, detail, limit, scope=scope)
                    except ok_verified_filing.CertificateUnavailable as exc:
                        return incomplete_identity(scope, detail, exc, candidates=[
                            (detail["identifier"], detail["name"], detail),
                            *((row["id"], row["name"], None) for row in rivals)])
                    except (ValueError, OSError):
                        tax_id, source = None, ""
                    if tax_id == scope["ein"]:
                        corroboration = "the EIN in " + source
                if not corroboration and not distinct_names:
                    options = list(dict.fromkeys(f"{item['name']} ({item['id']})" for item in [selected, *rivals]))
                    review = FilingIdentityReview("Oklahoma returned multiple plausible filings. Compare the EIN and organization address for "
                                 + "; ".join(options[:5]) + (f" and {len(options)-5} more" if len(options)>5 else "") + ".")
                    candidate_ids = list(dict.fromkeys(r["id"] for r in [*rivals, selected]))
                    canonical = current_filing_rows(item for receipt in receipts for item in receipt["rows"]
                                                   if item["id"] in candidate_ids)
                    if former_name:
                        canonical[selected["id"]] = dict(selected, name=detail["name"], legalNameStatus="legal in use")
                    by_id = {identifier: canonical[identifier] for identifier in candidate_ids}
                    review.candidates = [(i,r["name"],detail if i==selected["id"] else None) for i,r in by_id.items()]
                    if outcome.get("inspect_candidates") is True and len(by_id) <= 3:
                        supplied = outcome.get("candidate_details")
                        if supplied is None:
                            return {"phase":"inspect-filings", "filings":[{"id":i,"name":r["name"],
                                **({"legalNameStatus":"legal former"} if r.get("legalNameStatus")=="legal former" else {})}
                                for i,r in by_id.items()]}
                        if not isinstance(supplied,list) or len(supplied) != len(by_id):
                            raise ValueError("Oklahoma did not return all requested candidate details.")
                        checked = []
                        for identifier, row in by_id.items():
                            matches = [d for d in supplied if isinstance(d,dict) and d.get("identifier") == identifier]
                            if (len(matches) != 1 or matches[0].get("url") != ok_verified_filing.DETAIL_URL + identifier
                                    or (filing_name_key(str(matches[0].get("name", ""))) != filing_name_key(row["name"])
                                        and not verified_former_name(row, matches[0]))):
                                raise ValueError("Oklahoma candidate detail differs from the requested filing.")
                            checked.append((identifier,matches[0]["name"],matches[0]))
                        review.candidates = checked
                    raise review
        finally:
            master.REVIEWED_NAME_CONTEXT.reset(ctx)
        result = ok_verified_filing.recover(master, dict(scope, identifier=detail["identifier"],
                                                      verified_record_name=detail["name"]), detail, store=store)
        if former_name:
            note = (f" Oklahoma lists {selected['name']} as a former legal name on this same filing; "
                    f"its legal name in use is {detail['name']}.")
            for field in ("comments", "source_note"):
                result[field] = result.get(field, "") + note
        if distinct_names:
            if result.get("reason_code") != "OK_VERIFIED_CERTIFICATE":
                if result.get("success"):
                    raise FilingIdentityReview("Oklahoma returned related names and the selected filing has no verified registration certificate.")
                return result
            corroboration = "the complete legal name on the state-issued registration certificate; the other results have distinct legal names"
        if former_ids:
            note = " Oklahoma lists the matching legal name as In use on this filing and Former on filing " + ", ".join(sorted(former_ids)) + "."
            for field in ("comments", "source_note"):
                result[field] = result.get(field, "") + note
        if rivals:
            basis = corroboration or ("the EIN displayed on the filing" if detail.get("ein") else "the legal name and full office address in the same-EIN organization profile")
            note = f" A similarly named filing was also found. Filing {detail['identifier']} matched {basis}."
            for field in ("comments", "source_note"):
                result[field] = result.get(field, "") + note
        return result
    competing = outcome.get("phase") == "competing-filings"
    if competing:
        last_matches = {item["id"] for index, item in matched if index == len(receipts)-1}
        if len(last_matches) < 2:
            raise ValueError("Oklahoma did not return competing exact-name filings.")
    if ((not competing and (outcome.get("phase") != "complete" or len(receipts) != len(scope["terms"])))
            or any(r["assisted"] or (r["paged"] and not r["rows"]) for r in receipts)):
        raise ValueError("Oklahoma returned candidates or incomplete search coverage. Registration remains unconfirmed.")
    filings = {(item["id"], item["name"]) for receipt in receipts for item in receipt["rows"]}
    rejected = []
    if filings:
        if scope.get("first_page_limit") != 3 or len(receipts) > 3:
            raise ValueError("Oklahoma returned candidates outside the signed first-page search plan.")
        targets = {filing_name_key(name) for name in [scope["name"], *scope["alternate_names"]]}
        ctx = master.REVIEWED_NAME_CONTEXT.set({scope["ein"]: tuple(scope["alternate_names"])})
        try:
            candidates = sorted((identifier, name) for identifier, name in filings
                                if filing_name_key(name) in targets or
                                (scope.get("registry_name") and filing_identity_key(name) == filing_identity_key(scope["registry_name"])) or
                                master.registry_name_is_safe_for_org(name, scope["name"], scope["ein"]))
            exact = {filing_identity_key(n) for n in [scope["name"], *scope["alternate_names"]]}
            if any(filing_identity_key(n) in exact for _, n in candidates):
                candidates = [(i,n) for i,n in candidates if filing_identity_key(n) in exact
                              or not regional_university_variant(n, exact)]
            if candidates:
                candidate_ids = {identifier for identifier, _ in candidates}
                canonical = current_filing_rows(item for receipt in receipts for item in receipt["rows"]
                                                if item["id"] in candidate_ids)
                candidates = sorted((identifier, row["name"]) for identifier, row in canonical.items())
                review = FilingIdentityReview("Oklahoma returned plausible filings: " +
                    "; ".join(f"{name} ({identifier})" for identifier, name in candidates[:5]) +
                    ". Compare the filing EIN with the requested organization.")
                review.candidates = [(i,n,None) for i,n in candidates]
                if outcome.get("inspect_candidates") is not True or len(candidates) > 3:
                    raise review
                details = outcome.get("candidate_details")
                if details is None:
                    return {"phase": "inspect-filings",
                            "filings": [{"id": identifier, "name": name,
                                **({"legalNameStatus":"legal former"} if canonical[identifier].get("legalNameStatus")=="legal former" else {})}
                                for identifier, name in candidates]}
                if not isinstance(details, list) or len(details) != len(candidates):
                    raise FilingIdentityReview("Oklahoma did not return all requested candidate details.")
                validated = []
                positives = []
                canceled = []
                remaining = []
                for (identifier, name), detail in zip(candidates, details):
                    if (not isinstance(detail, dict) or detail.get("identifier") != identifier or
                            detail.get("url") != ok_verified_filing.DETAIL_URL + identifier or
                            (filing_name_key(str(detail.get("name", ""))) != filing_name_key(name)
                             and not verified_former_name(canonical[identifier], detail))):
                        raise ValueError("Oklahoma candidate detail differs from the requested filing.")
                    name = detail["name"]
                    validated.append((identifier, name, detail))
                    try:
                        latest = ok_verified_filing.latest_filings(detail.get("rows"))
                    except (ValueError, TypeError, KeyError):
                        latest = []
                    if (len(latest) == 1 and latest[0]["type"] == "Notice of Cancellation"
                            and detail.get("status") in {"Expired", "Cancelled", "Canceled"}):
                        canceled.append((name, latest[0]))
                    else:
                        remaining.append((identifier, name, detail))
                review.candidates = validated
                identity_deadline = time.monotonic() + 22
                current = [d for _, _, d in remaining if d.get("status") in {"Active", "In Existence"}]
                if len(current) == 1 and len(remaining) > 1 and not canceled:
                    selected = current[0]
                    target = filing_identity_key(scope.get("registry_name") or scope["name"])
                    older = [d for _, _, d in remaining if d is not selected]
                    if (filing_identity_key(selected["name"]) == target
                            and all(d.get("status") == "Expired" and filing_identity_key(d["name"]) == target for d in older)
                            and (not selected.get("ein") or str(selected["ein"]).replace("-", "") == scope["ein"])):
                        try:
                            issued = ok_verified_filing.certificate_document(selected["rows"])
                            issued_on = datetime.strptime(issued["date"], "%B %d, %Y")
                            earlier = all(datetime.strptime(row["date"], "%B %d, %Y") < issued_on
                                          for d in older for row in ok_verified_filing.latest_filings(d["rows"]))
                        except (KeyError, TypeError, ValueError):
                            earlier = False
                        # Verify the current account itself before spending the
                        # same identity allowance on an older expired account.
                        current_identity = False
                        identity_pages = ()
                        tax_source = ''
                        if earlier:
                            current_identity = (confirms_competing_name(master, scope, selected, []) or
                                                corroborated_mailing_address(master, scope, selected))
                            if not current_identity and selected.get('source_originals'):
                                try:
                                    tax_id, tax_source = ok_verified_filing.filing_tax_id(
                                        master, selected, identity_deadline, scope=scope, control_headers=True)
                                    current_identity = tax_id == scope['ein']
                                    proof = re.fullmatch(r'document ([0-9]+) pages ([0-9]+(?:, [0-9]+)*)', tax_source)
                                    if current_identity and proof and proof[1] == issued['document']:
                                        identity_pages = tuple(int(p)-1 for p in proof[2].split(', '))
                                except (ValueError, OSError, TimeoutError):
                                    pass
                        if earlier and current_identity:
                            result = ok_verified_filing.recover(master, dict(scope, identifier=selected["identifier"],
                                verified_record_name=selected["name"]), selected, store=store, identity_pages=identity_pages)
                            if result.get("reason_code") == "OK_VERIFIED_CERTIFICATE":
                                note = " The other same-name accounts are expired and their last filings predate this certificate."
                                if identity_pages:
                                    note += ' The requested EIN was verified in ' + tax_source + '; those original pages are included.'
                                result["comments"] += note
                                result["source_note"] = result["comments"]
                            return result
                office_confirmed = set()
                unresolved = []
                for identifier, name, detail in remaining:
                    # For multiple accounts, full legal name and the complete
                    # same-EIN office can bind each account separately. Never
                    # infer a rival's identity from the selected account.
                    if not detail.get("ein") and confirms_competing_name(master, scope, detail, []):
                        positives.append(detail)
                        office_confirmed.add(identifier)
                        continue
                    if (len(remaining) == 1 and not detail.get("ein")
                            and filing_identity_key(name) == filing_identity_key(scope.get("registry_name") or scope["name"])):
                        positives.append(detail)
                        continue
                    try:
                        if matching_filing_office(master, scope, detail, identity_deadline):
                            positives.append(detail)
                            office_confirmed.add(identifier)
                            continue
                        tax_id, source = ok_verified_filing.filing_tax_id(master, detail, identity_deadline, scope=scope)
                    except ok_verified_filing.CertificateUnavailable as exc:
                        unresolved.append((detail, exc))
                        continue
                    except (ValueError, OSError, TimeoutError) as exc:
                        unresolved.append((detail, exc))
                        continue
                    if not tax_id:
                        unresolved.append((detail, None))
                        continue
                    if tax_id == scope["ein"]:
                        positives.append(detail)
                    else:
                        review.candidates = [r for r in review.candidates if r[0] != identifier]
                        rejected.append(f"{name} (filing {identifier}, EIN {tax_id[:2]}-{tax_id[2:]}, {source})")
                if unresolved:
                    pending, error = unresolved[0]
                    if isinstance(error, ok_verified_filing.CertificateUnavailable):
                        return incomplete_identity(scope, pending, error, candidates=review.candidates)
                    review.args = (f"{review} Filing {pending['identifier']} supplied no verifiable EIN or corroborated legal name and full office address.",)
                    raise review
                if len(positives) > 1:
                    # Both accounts must independently identify the entered EIN. Use a
                    # later issued registration only when every rival is explicitly expired.
                    active = [d for d in positives if d.get("status") in {"Active", "In Existence"}]
                    if len(active) != 1 or any(d is not active[0] and d.get("status") != "Expired" for d in positives):
                        raise review
                    try:
                        current = ok_verified_filing.certificate_document(active[0].get("rows"))
                        previous = [entry for d in positives if d is not active[0]
                                    for entry in ok_verified_filing.latest_filings(d.get("rows"))]
                        issued = datetime.strptime(current["date"], "%B %d, %Y")
                        later = all(issued > datetime.strptime(entry["date"], "%B %d, %Y") for entry in previous)
                    except (TypeError, ValueError, KeyError) as exc:
                        raise review from exc
                    if not later:
                        raise review
                    positives = active
                if canceled:
                    if len(positives) != 1 or positives[0].get("status") not in {"Active", "In Existence"}:
                        raise review
                    try:
                        issued = ok_verified_filing.certificate_document(positives[0].get("rows"))
                        issued_on = datetime.strptime(issued["date"], "%B %d, %Y")
                        later = all((filing_identity_key(n) == filing_identity_key(positives[0]["name"])
                                     or positives[0]["identifier"] in office_confirmed)
                                    and issued_on > datetime.strptime(row["date"], "%B %d, %Y")
                                    for n, row in canceled)
                    except (TypeError, KeyError, ValueError) as exc:
                        raise review from exc
                    if not later:
                        raise review
                if positives:
                    detail = positives[0]
                    result = ok_verified_filing.recover(master, dict(scope, identifier=detail["identifier"],
                            verified_record_name=detail["name"]), detail, store=store)
                    if detail["identifier"] in office_confirmed and result.get("success"):
                        note = " The filing's legal name and full organization address matched records for the requested EIN."
                        result["comments"] = result.get("comments", "") + note
                        result["source_note"] = result["comments"]
                    return result
        finally:
            master.REVIEWED_NAME_CONTEXT.reset(ctx)
    if competing and len(receipts) < len(scope["terms"]):
        raise FilingIdentityReview("The competing Oklahoma filings did not establish the requested identity. "
                                  "The remaining planned searches were not completed.")
    if any(not pagination_complete(receipt,scope) for receipt in receipts):
        # A matching, independently verified filing can establish a positive
        # above. Unrelated first-page rows cannot establish a complete negative
        # while the registry still offers uninspected result pages.
        note = ("Oklahoma returned additional result pages that were not checked. "
                "No matching filing was verified in the pages read; registration remains unconfirmed. "
                "Searches: " + " / ".join(scope["terms"]) + ".")
        if rejected:
            note += " The following filings showed a different EIN: " + "; ".join(rejected) + "."
        return attach_receipts(scope, receipts, dict(state="OK", ein=scope["ein"],
            organization_name=scope["name"], status="Unable to Confirm", success=False,
            reason_code="OK_SEARCH_RESULTS_INCOMPLETE", status_reason="OK_SEARCH_RESULTS_INCOMPLETE",
            source_url=SEARCH_URL, comments=note, source_note=note), store=store)
    result=dict(state="OK", ein=scope["ein"], organization_name=scope["name"], status="Not Registered",
                success=True, reason_code="OK_COMPLETED_EMPTY_SEARCHES", source_url=SEARCH_URL,
                comments="Oklahoma returned no records for each completed search. The search history lists the terms used.")
    if filings:
        result["reason_code"] = ("OK_NO_MATCH_ON_THREE_FIRST_PAGES" if len(receipts) == 3
                                 else "OK_NO_MATCH_ON_PLANNED_FIRST_PAGES")
        result["comments"] = "No matching Oklahoma filing appeared in the completed planned searches: " + " / ".join(scope["terms"]) + "."
        if any(r.get('pagination_schema')==1 for r in receipts):result['reason_code']='OK_NO_MATCH_ON_COMPLETED_PAGES'
    if rejected:
        result["comments"] += " The following filings showed a different EIN: " + "; ".join(rejected) + "."
    return attach_receipts(scope, receipts, result, store=store)


def attach_receipts(scope, receipts, result, *, store=None):
    now = time.time()
    record=dict(state="OK",purpose="registration",organization_name=scope["name"],ein=scope["ein"],issued=scope["issued"],
                alternate_names=scope["alternate_names"],source_archive_run_id=scope["id"].replace("-",""),completed=[])
    for i, receipt in enumerate(receipts):
        pending=dict(query_id=str(i+1),query=dict(state="OK",operation="search",name=receipt["term"]))
        completed = {**pending,**search_history.complete_receipt(record,pending,{"rows":receipt["rows"]},now)}
        if receipt["paged"] and not pagination_complete(receipt,scope):
            initial=receipt.get('initial_page')
            completed["search_receipt"]["outcome"] = (f'Returned page {initial} read; other result pages not checked' if type(initial)is int and initial>1 else "First page read; additional result pages not checked")
        elif receipt.get('pagination_schema')==1:
            completed['search_receipt']['outcome']='All '+str(len(receipt['pages']))+' consecutive result pages read'
            # Keep the already-validated native page proof losslessly. Repeating
            # every source row as JSON exceeded the shared 150 KB history bound
            # for broad completed searches, even after optional summaries fell
            # away. Compression changes storage only; no page or row is dropped.
            raw=json.dumps(receipt['pages'],ensure_ascii=False,separators=(',',':')).encode('utf-8')
            completed['search_receipt']['result_pages_archive']={
                'encoding':'zlib+base64','uncompressed_bytes':len(raw),
                'sha256':hashlib.sha256(raw).hexdigest(),
                'data':base64.b64encode(zlib.compress(raw)).decode('ascii')}
        record["completed"].append(completed)
    return search_history.attach(record,result,store=store,now=now)
