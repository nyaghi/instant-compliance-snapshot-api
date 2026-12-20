"""Bound NC filing dates to the selected record or small signed choice set."""

CORE=('name','identifier','raw_status','status','expiration','license_category',
      'street','location','postal_code','region','source_last_application')
RENEWAL=('renewal','renewal_label','renewal_type','renewal_url')


def enrich(master,result,collect):
    row=getattr(result,'_cc_license_record',None)
    if result.state!='NC':
        return result
    review=getattr(result,'_cc_identity_review',None)
    if review:
        # A later signed identity decision cannot retrieve optional history.
        # Preserve the actual dates before packing the existing small choice
        # set, without accepting identities or changing record/status selection.
        rows=[r for r in review.get('records',[]) if r.get('_identity_outcome') in {'accepted','possible'}]
        if not 1<=len(rows)<=3:
            return result
    elif (result.success and isinstance(row,dict)
          and row.get('identifier')==getattr(result,'matched_registry_identifier',None)):
        rows=[row]
    else:
        return result
    for row in rows:
        if str(row.get('identifier','')).startswith(('SL','EX')):
            _enrich_record(master,result,row,collect)
    return result


def _enrich_record(master,result,row,collect):
    query=dict(state='NC',operation='detail',identifier=row['identifier'],url=row['url'],history='selected')
    # NYConnectorQueryNeeded is deliberately propagated for the signed browser
    # continuation. A missing optional history never becomes non-registration.
    try:
        detail=collect(query)
    except TimeoutError:
        return result
    try:
        master.final_four_clean_evidence(detail,query)
        bound=master.nc_charity_profile_evidence(row,detail['fields'])
        if any(bound.get(k)!=row.get(k) for k in CORE):
            raise ValueError('Selected NC profile changed during optional history')
        history=detail.get('filings')
        if history is not None:
            enriched=master.nc_charity_profile_evidence(row,detail['fields'],history)
            for k in RENEWAL:
                if k in enriched:row[k]=enriched[k]
    except (ValueError,KeyError,TypeError):
        note="North Carolina's renewal filing history was incomplete; the last-renewal date remains blank."
        row['date_evidence_note']=note
        if note not in result.source_note:result.source_note+=' '+note
