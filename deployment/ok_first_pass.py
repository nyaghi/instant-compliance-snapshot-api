"""Bind the public Oklahoma search and its evidence to one staging lookup."""
import re
import time
import uuid

from deployment import ok_verified_filing, search_history
from deployment.ok_source import SEARCH_URL


def filing_name_key(name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    if len(words) >= 3 and words[-1] in {"inc", "incorporated"}:
        words.pop()
    return "".join(words)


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
    terms = list({term.casefold(): term for term in plan}.values())
    if not 1 <= len(terms) <= 40 or any(not term.strip() or len(term) > 300 for term in terms):
        raise ValueError("The Oklahoma search terms exceed the supported form limits.")
    ident, now = str(uuid.uuid4()), time.time()
    scope = dict(kind="ok-first-pass-v1", id=ident, owner=owner, ein=ein, name=name.strip(),
                 terms=terms, alternate_names=names, issued=now, expires=now+600, version=master.APP_VERSION)
    return dict(id=ident, terms=terms, token=master.identity_review_pack(scope),
                recovery_token=master.identity_review_pack(dict(scope,kind="ok-verified-filing-v1",identifier="")))


def finish(master, scope, outcome, *, store=None):
    if scope.get("kind") != "ok-first-pass-v1" or not isinstance(outcome, dict):
        raise ValueError("Invalid Oklahoma search.")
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
        if not isinstance(rows, list) or len(rows)>200 or row.get("phase") != ("rows" if rows else "empty"):
            raise ValueError("Oklahoma did not confirm a complete search response.")
        for item in rows:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not 1<=len(item["name"].strip())<=500 or not re.fullmatch(r"\d{1,20}", str(item.get("id",""))):
                raise ValueError("An Oklahoma result row is incomplete.")
            if filing_name_key(item["name"])==filing_name_key(scope["name"]):
                matched.append((i,item["id"]))
    if outcome.get("phase") == "detail":
        detail = outcome.get("detail")
        if not isinstance(detail, dict) or not isinstance(detail.get("name"),str) or matched != [(len(receipts)-1,detail.get("identifier"))]:
            raise ValueError("The filing is not the unique matching record in the completed Oklahoma search.")
        selected = next(item for item in receipts[-1]["rows"] if item["id"] == detail["identifier"])
        if norm(selected["name"]) != norm(detail["name"]):
            raise ValueError("The filing detail name differs from the selected Oklahoma search row.")
        # Oklahoma's established matching policy inspects page one. A unique full name
        # can identify a candidate there. Nearby identities still require review.
        ctx = master.REVIEWED_NAME_CONTEXT.set({scope["ein"]: tuple(scope["alternate_names"])})
        try:
            if not norm(scope["name"]) or not master.registry_name_is_safe_for_org(detail["name"],scope["name"],scope["ein"]):
                raise ValueError("The Oklahoma name does not establish this filing identity.")
            for receipt in receipts:
                for item in receipt["rows"]:
                    if item["id"] != detail["identifier"] and master.registry_name_is_safe_for_org(item["name"],scope["name"],scope["ein"]):
                        raise ValueError("Oklahoma returned another plausible filing for this organization.")
        finally:
            master.REVIEWED_NAME_CONTEXT.reset(ctx)
        return ok_verified_filing.recover(master, dict(scope, identifier=detail["identifier"],
                                                      verified_record_name=selected["name"]), detail, store=store)
    if (outcome.get("phase")!="complete" or len(receipts)!=len(scope["terms"])
            or any(r["phase"]!="empty" or r["paged"] or r["assisted"] for r in receipts)):
        raise ValueError("Oklahoma returned candidates or incomplete search coverage. Registration remains unconfirmed.")
    now=time.time()
    result=dict(state="OK", ein=scope["ein"], organization_name=scope["name"], status="Not Registered",
                success=True, reason_code="OK_COMPLETED_EMPTY_SEARCHES", source_url=SEARCH_URL,
                comments="Oklahoma returned no records for each completed search. The search history lists the terms used.")
    record=dict(state="OK",purpose="registration",organization_name=scope["name"],ein=scope["ein"],issued=scope["issued"],
                alternate_names=scope["alternate_names"],source_archive_run_id=scope["id"].replace("-",""),completed=[])
    for i, receipt in enumerate(receipts):
        pending=dict(query_id=str(i+1),query=dict(state="OK",operation="search",name=receipt["term"]))
        record["completed"].append({**pending,**search_history.complete_receipt(record,pending,{"rows":[]},now)})
    return search_history.attach(record,result,store=store,now=now)
