"""Bind the original ND results grid to an already-decided inactive consensus."""
import hashlib,re,time

URL='https://firststop.sos.nd.gov/search/charitable'

def capture(page,records,result,lookup_deadline):
    from deployment.state_snapshots import CURRENT,DEADLINE
    run=CURRENT.get()
    if run is None or run.state!='ND' or result.status_reason!='ND_MATCHING_RECORDS_INACTIVE':return
    selected=[{'id':str(r.get('RECORD_NUM') or r.get('ID') or ''),
               'name':str((r.get('TITLE') or [''])[0]),'status':str(r.get('STATUS') or '')} for r in records]
    if (not 2<=len(selected)<=10 or len({r['id'] for r in selected})!=len(selected)
            or any(not re.fullmatch(r'\d{10}',r['id']) or not r['name']
                   or not re.fullmatch(r'inactive(?:\s*[-â€“â€”]\s*(?:involuntary|voluntary))?',r['status'],re.I) for r in selected)):
        return
    identifier=', '.join(r['id'] for r in selected)
    if result.matched_registry_identifier!=identifier:return
    start=time.monotonic();stop=min(start+8,DEADLINE.get()-1,start+max(0,lookup_deadline-time.perf_counter()))
    fact={'adapter':'ND-existing-inactive-results','outcome':'not_started','record_count':len(selected)}
    run.visual_adapter_facts.append(fact)
    def ms(reserve=0):
        remaining=stop-time.monotonic()-reserve
        if remaining<=0:raise TimeoutError('ND_consensus_capture_reserve')
        return max(1,int(remaining*1000))
    check=r'''wanted=>{
      const norm=s=>(s||'').replace(/\s+/g,' ').trim();
      const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
      if(/verify you are human|access denied|just a moment/i.test(document.body.innerText))return null;
      const rows=[...document.querySelectorAll('table tr')].filter(visible);
      const actual=[];
      for(const record of wanted){
        const found=rows.filter(r=>[...r.cells].some(c=>norm(c.innerText)===record.id));
        if(found.length!==1)return null;
        const cells=[...found[0].cells].map(c=>norm(c.innerText));
        // The publisher places name, entity type and a caret in one cell.
        // Match the complete name label, never the combined cell or a prefix.
        const nameCell=found[0].cells[0];
        const names=[norm(nameCell.innerText),...[...nameCell.querySelectorAll('span.cell')]
          .filter(visible).map(e=>norm(e.innerText))];
        if(!names.some(c=>c.toLowerCase()===norm(record.name).toLowerCase())
          ||!cells.some(c=>c===norm(record.status)))return null;
        actual.push({id:record.id,name:record.name,status:record.status});
      }
      return actual;
    }'''
    try:
        if page.url!=URL or stop-start<3:fact['outcome']='deadline_or_route';return
        page.wait_for_function(check,arg=selected,timeout=ms(2))
        before=page.evaluate(check,selected)
        text=page.inner_text('body',timeout=ms(1))
        raw=page.screenshot(type='jpeg',quality=80,full_page=True,timeout=ms(.5))
        if page.url!=URL or not before or page.evaluate(check,selected)!=before or time.monotonic()>=stop:
            fact['outcome']='source_changed';return
        digest=hashlib.sha256(raw).hexdigest()
        binding=(result.matched_registry_name,identifier,result.raw_status_text)
        run.nd_consensus_image_bindings={digest:binding}
        run.document(URL,raw,'image',text,note='Original North Dakota results showing every inactive registration used in this conclusion.')
        fact['outcome']='captured' if any(hashlib.sha256(d[1]).hexdigest()==digest for d in run.documents) else 'document_rejected'
        if fact['outcome']!='captured':run.nd_consensus_image_bindings={}
    except Exception as exc:fact.update(outcome='unavailable',error_type=type(exc).__name__)
    finally:
        fact['total_ms']=round((time.monotonic()-start)*1000,2);run.capture_ms+=fact['total_ms']

def image_bound(run,row,url,raw,kind):
    return bool(kind=='image' and url==URL and row.get('state')=='ND'
        and row.get('status_reason')=='ND_MATCHING_RECORDS_INACTIVE'
        and row.get('status')=='Closed / Withdrawn / Canceled'
        and getattr(run,'nd_consensus_image_bindings',{}).get(hashlib.sha256(raw).hexdigest())
        ==(row.get('matched_registry_name'),row.get('matched_registry_identifier'),row.get('raw_status_text')))

def prepare_details(master, record, result):
    """Collect original detail images only after the signed search established the outcome."""
    complete = {"phase": "complete", "result": result}
    ids = (result.get("matched_registry_identifier") or "").split(", ")
    if (result.get("state") != "ND" or result.get("evidence_url")
            or result.get("status_reason") != "ND_MATCHING_RECORDS_INACTIVE"
            or not 2 <= len(ids) <= 3 or len(set(ids)) != len(ids)
            or any(not re.fullmatch(r"[0-9]{10}", ident) for ident in ids)):
        return complete
    searches = [entry["evidence"] for entry in record["completed"] if entry["query"]["operation"] == "search"]
    if not searches:
        return complete
    rows = {row["identifier"]: row for row in searches[-1].get("rows", [])}
    if any(ident not in rows or not inactive(rows[ident]["raw_status"]) for ident in ids):
        return complete
    record["nd_evidence_result"] = result
    record["nd_detail_queries"] = [dict(state="ND", operation="detail", name=rows[i]["name"], identifier=i) for i in ids]
    return next_detail(master, record)


def inactive(status):
    return re.fullmatch(r"inactive(?:\s*[-\u2013\u2014]\s*(?:involuntary|voluntary))?", status.strip(), re.I) is not None


def next_detail(master, record):
    import secrets
    result = record["nd_evidence_result"]
    remaining = record["expires"] - time.time()
    if not record["nd_detail_queries"] or remaining < 4:
        return {"phase": "complete", "result": result}
    pending = {"query": record["nd_detail_queries"].pop(0), "query_id": secrets.token_urlsafe(18)}
    record["pending"] = pending
    try:
        token = master.ny_connector_pack(record)
    except ValueError:
        return {"phase": "complete", "result": result}
    return {"phase": "search", **pending, "check_token": token, "expires_in": int(remaining),
            "lookup_remaining_ms": int(remaining * 1000)}


def finish_detail(master, record, payload, action):
    from deployment import nd_browser, state_snapshots as snapshots
    pending = record["pending"]
    if action not in {"advance", "fail"} or payload.get("query_id") != pending["query_id"]:
        return 409, {"error": "This response belongs to a different North Dakota detail."}
    result = record["nd_evidence_result"]
    complete = {"phase": "complete", "result": result}
    if action == "fail":
        return 200, complete
    query = pending["query"]
    try:
        evidence = nd_browser.clean(payload.get("evidence"), query)
    except (ValueError, TypeError):
        return 200, complete
    if not inactive(evidence["fields"]["Status"]):
        return 200, {"phase": "complete", "result": master.final_four_connector_failure(
            record, diagnostic="North Dakota detail status conflicts with the completed inactive search results.")}
    snapshots.connector_archive(record, payload, query, evidence)
    ref = next((ref for ref in reversed(record.get("source_snapshots", []))
                if ref.get("state") == "ND" and ref.get("operation") == "detail"
                and ref["ein"] == snapshots.digits(result["ein"])
                and ref["identifier"] == query["identifier"] and ref["record_name"] == query["name"]), None)
    if ref is None:
        return 200, complete
    record.setdefault("nd_consensus_refs", []).append(ref)
    if record["nd_detail_queries"]:
        return 200, next_detail(master, record)
    result = attach_details(record, result)
    return 200, {"phase": "complete", "result": result}


def attach_details(record, result):
    import base64, json
    from deployment import state_snapshots as snapshots
    refs = record["nd_consensus_refs"]
    if [r["identifier"] for r in refs] != result["matched_registry_identifier"].split(", "):
        return result
    store = snapshots.STORE_OVERRIDE.get() or snapshots.STORE
    run = record.get("source_archive_run_id")
    if not store or not run:
        return result
    pages = []
    for ref in refs:
        match = re.fullmatch(r"/state-snapshots/([0-9a-f]{64})\.pdf", ref["url"])
        stored = store.load(match[1]) if match else None
        if not stored:
            return result
        meta, raw, _ = stored
        if (meta.get("run_id") != run or meta.get("state") != "ND"
                or meta.get("ein") != snapshots.digits(result["ein"]) or meta.get("identifier") != ref["identifier"]
                or meta.get("record_name") != ref["record_name"] or meta.get("source_url") != URL or meta.get("kind") != "image"):
            return result
        pages.append(base64.b64encode(raw).decode("ascii"))
    asset = snapshots.asset_for(json.dumps(pages).encode(), kind="image_pages", state="ND", ein=result["ein"],
        run_id=run, source_url=URL, record_name=result["matched_registry_name"], identifier=result["matched_registry_identifier"],
        capture_note="Original North Dakota details for each inactive registration.")
    try:
        ref = snapshots.archive(asset, ein=result["ein"], state="ND", run_id=run, store=store)
    except ValueError:
        return result
    return dict(result, evidence_url=ref["url"], evidence_captured_at=ref["captured_at"], evidence_capture="saved")
