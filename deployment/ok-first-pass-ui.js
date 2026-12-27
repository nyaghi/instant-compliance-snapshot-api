function oklahomaMessage(command, request, signal, trace) {
  const callId = crypto.randomUUID();
  const started=performance.now();
  const boundedSourceWait=command==='start'&&typeof document!=='undefined'&&document.documentElement?.dataset?.ccOkSourceWait==='1';
  let filingOpened=false;
  let filing=request.filing || '',stage=filing?'navigation':'';
  let selected;
  const selectedResult = response => selected && response?.phase==='connector-deadline'
    ? {...response,selected} : response;
  return new Promise((resolve, reject) => {
    const clean = () => {
      clearTimeout(timer);
      window.removeEventListener('message',receive);
      signal?.removeEventListener('abort',abort);
    };
    const cancel = () => {
      window.postMessage({channel:'cc-ok-first-request', callId:crypto.randomUUID(), command:'cancel',id:request.id},location.origin);
      clean();
    };
    const abort = () => {
      cancel();
      reject(Error('Oklahoma check stopped.'));
    };
    const expired = () => {
      cancel();
      resolve(selectedResult({phase:'connector-deadline',filing,stage}));
    };
    const allowDetail = () => {
      const elapsed=performance.now()-started;
      clearTimeout(timer);
      timer=setTimeout(expired,Math.max(0,Math.min((boundedSourceWait?90000:60000)-elapsed,Math.max(35000-elapsed,30000))));
    };
    const receive = event => {
      if(event.source!==window || event.origin!==location.origin || event.data?.callId!==callId)return;
      if(event.data.channel==='cc-ok-filing-opened' && command==='start' && !filingOpened){
        filingOpened=true;
        if(typeof event.data.filing==='string' && /^\d{1,20}$/.test(event.data.filing))filing=event.data.filing;
        if (filing && typeof event.data.name === 'string' && Array.isArray(event.data.receipts) &&
            event.data.receipts.at(-1)?.rows?.some(row=>row.id===filing && row.name===event.data.name))
          selected={id:filing,name:event.data.name,receipts:event.data.receipts};
        trace?.('Oklahoma selected filing',{state:'OK',filing,elapsed_ms:Math.round(performance.now()-started)});
        stage='navigation';
        allowDetail();
        return;
      }
      if(event.data.channel==='cc-ok-detail-stage' && ['start','selected-detail'].includes(command) && filing && event.data.filing===filing){
        if (['reading','capture'].includes(event.data.stage))
          trace?.('Oklahoma filing '+event.data.stage,{state:'OK',filing,elapsed_ms:Math.round(performance.now()-started)});
        if(stage==='navigation' && event.data.stage==='reading'){
          stage='reading';
          allowDetail();
        }else if(event.data.stage==='capture' && (stage==='navigation' || stage==='reading')){
          stage='capture';
        }
        return;
      }
      if(event.data.channel!=='cc-ok-first-response')return;
      clean();
      const response=event.data.response;
      if(trace && response?.firstSearch){
        const first=response.firstSearch;
        const observations=[first,...(Array.isArray(first.following)?first.following.slice(0,39):[])];
        observations.forEach((t,index)=>{
          const detail={state:'OK',term_number:index+1};
          if(request.terms?.[index])detail.term=request.terms[index];
          if(!t)return;
          if(Number.isFinite(t.opened))detail.term_opened_at=t.opened;
          if(Number.isFinite(t.formRefresh))detail.form_refresh_at=t.formRefresh;
          if(Number.isFinite(t.ready))detail.form_ready_at=t.ready;
          if(Number.isFinite(t.clicked))detail.clicked_at=t.clicked;
          if([0,1,2].includes(t.clicks))detail.search_clicks=t.clicks;
          if(Number.isFinite(t.sourcePauseReadUntil)&&Number.isFinite(t.clicked)
              &&t.sourcePauseReadUntil>=t.clicked&&t.sourcePauseReadUntil-t.clicked<=60000)
            detail.source_pause_read_until_ms=t.sourcePauseReadUntil-t.clicked;
          if(Number.isFinite(t.finalResponseReadUntil)&&Number.isFinite(t.clicked)
              &&t.finalResponseReadUntil>=t.clicked&&t.finalResponseReadUntil-t.clicked<=60000)
            detail.final_response_read_until_ms=t.finalResponseReadUntil-t.clicked;
          for(const key of ['attached','notice','cleared','visible','read','last','refused','cancelled','postNavigation','retried','clickEvent','retryClickEvent','reloaded']){
            const ms=t[key]-t.clicked;
            if(Number.isFinite(ms) && ms>=0 && ms<=60000)detail[key+'_ms']=ms;
          }
          if(['waiting','verification','rows','empty','name','incomplete','changed-name'].includes(t.lastPhase))detail.last_phase=t.lastPhase;
          trace(index===0?'Oklahoma first search observed':'Oklahoma later search observed',detail);
        });
      }
      // An interrupted term can follow successfully read pages on the same run.
      const interruption = response?.phase === 'source-unavailable' && !response.progress?.filing
        || /^Oklahoma did not finish loading the (search form|name form|search results) within the lookup deadline[.]$/.test(response?.error || '');
      if (interruption && !filingOpened && response.firstSearch && request.terms) {
        const first = response.firstSearch;
        const seen = [first, ...(Array.isArray(first.following) ? first.following : [])];
        const pages = [];
        for (const t of seen) {
          if (!Number.isFinite(t?.clicked) || !Number.isFinite(t?.read) || t.read < t.clicked
              || !['rows','empty'].includes(t.lastPhase)) break;
          const term = request.terms[pages.length];
          const entry = response.progress?.completed?.[pages.length];
          const page = {term, phase:t.lastPhase};
          if (entry?.term === term && Number.isInteger(entry.count)) page.count = entry.count;
          pages.push(page);
        }
        const next = seen[pages.length];
        if (next && seen.length === pages.length + 1 && pages.length < request.terms.length
            && (pages.length || (next.lastPhase === 'verification' && next.clicks > 0))) {
          resolve({phase:'partial', pages, term:request.terms[pages.length], submitted:next.clicks > 0,
            reason:next.lastPhase === 'verification' || response.phase === 'source-unavailable' ? 'verification' : 'deadline'});
          return;
        }
      }
      if(response?.firstSearch)delete response.firstSearch;
      if(response?.error && /^Oklahoma did not finish loading the (search form|name form|search results) within the lookup deadline\.$/.test(response.error)){
        resolve({phase:'search-timeout',message:response.error});
      }else if(!response || response.error){
        reject(Error(response?.error || 'No Oklahoma connector response.'));
      }else resolve(selectedResult(response));
    };
    const acceptedFinalReader=typeof document!=='undefined'&&document.documentElement?.dataset?.ccOkAcceptedFinal==='1';
    let timer=setTimeout(expired,boundedSourceWait?65000:command==='start'&&acceptedFinalReader?40000:35000);
    if(signal?.aborted){abort();return;}
    window.addEventListener('message',receive);
    signal?.addEventListener('abort',abort,{once:true});
    window.postMessage({...request,channel:'cc-ok-first-request',callId,command,
      ...(boundedSourceWait?{sourceWait:'bounded-source-wait-v1'}:{})},location.origin);
  });
}

async function oklahomaLookup(options, previous) {
  // Keep the reviewed names and server-issued order scoped to this result.
  // Retrying still requires a new signed lookup and fresh registry evidence.
  const saved = options.searchPlan;
  const aliases = Object.freeze([...(saved?.aliases ?? options.aliases ?? [])]);
  let terms = saved?.terms;
  const attempt = async prior => {
    const row = await oklahomaLookupOnce({...options, aliases, observePlan:plan => {
      if (!Array.isArray(plan.terms)) throw Error('Oklahoma returned an invalid search plan.');
      if (terms && (terms.length !== plan.terms.length || terms.some((term,i) => term !== plan.terms[i])))
        throw Error('The Oklahoma search plan changed. Start a fresh check to use the new plan.');
      terms = Object.freeze([...plan.terms]);
      options.trace?.('Oklahoma search plan', {state:'OK', terms:[...terms]});
    }}, prior);
    return {...row, reviewed_alternate_names:aliases, ok_search_plan:{aliases, terms}};
  };
  const first = await attempt(previous);
  if (previous || options.postRun || options.signal?.aborted ||
      !['OK_SEARCH_DEADLINE','OK_FORM_NO_RESULT'].includes(first.reason_code)) return first;
  options.trace?.('Oklahoma search recovery started', {state:'OK',reason_code:first.reason_code});
  options.onRecovery?.('Retrying Oklahoma');
  try {
    const second = await attempt();
    options.trace?.('Oklahoma search recovery finished', {state:'OK',status:second.status,reason_code:second.reason_code});
    return {...second, first_pass_reason:first.reason_code};
  } finally {
    options.onRecovery?.('');
  }
}

// Only the current tab can resume its latest validated document. Keep it in memory
// until the retry completes or the signed lookup expires, and never retain credentials.
let pendingOklahomaDocument;
let pendingOklahomaTimer;
async function oklahomaLookupOnce({apiBase,credentials,name,ein,aliases,signal,trace,documentRetryId,observePlan,finalStatusRetry}, previous) {
  async function api(action, payload) {
    const timeout=AbortSignal.timeout(40000);
    let body=JSON.stringify({...credentials,...payload,action});
    if (body.length > 8000000 && payload.outcome) {
      // Individual records may fit while several competing records do not.
      // Drop optional PDF transfers before sending. The server still checks
      // every filing and can read the document directly when available.
      const outcome={...payload.outcome};
      const details=outcome.candidate_details || (outcome.detail ? [outcome.detail] : []);
      const trimmed=details.map(detail=>({...detail}));
      const transfers=trimmed.filter(d=>d.source_originals?.length).sort((a,b)=>
        Number(b.status==='Expired')-Number(a.status==='Expired'));
      for (const detail of transfers) {
        delete detail.source_originals;
        if (outcome.candidate_details) outcome.candidate_details=trimmed;
        else outcome.detail=trimmed[0];
        body=JSON.stringify({...credentials,...payload,outcome,action});
        if (body.length<=8000000) break;
      }
    }
    const response=await fetch(apiBase+'/api/final-four-connector',{method:'POST',
      headers:{'Content-Type':'application/json','Authorization':'Bearer '+credentials.admin_passcode},
      signal:signal?AbortSignal.any([timeout,signal]):timeout,
      body});
    const value=await response.json();
    if (!response.ok) {
      const error = Error(value.error || 'Oklahoma filing could not be verified.');
      if (response.status === 422 && value.reason_code === 'OK_FILING_IDENTITY_REVIEW')
        error.reasonCode = value.reason_code;
      throw error;
    }
    return value;
  }
  const base={state:'OK',ein,organization_name:name,status:'Unable to Confirm',success:false,
    source_url:'https://business.sos.ok.gov/corp/charityInquiryFind.aspx'};
  let plan=previous;
  try {
    async function finishDocument(token, outcome, completed = []) {
      const canInspect = typeof document!=='undefined' && document.documentElement?.dataset?.ccOkSelectedDetail==='1';
      const inspectCandidates=canInspect && ['complete','competing-filings','detail'].includes(outcome.phase);
      const verifyingAt=performance.now();
      const finish = outcome => api('ok-first-finish',{token,outcome,review_unverified_certificate:finalStatusRetry === true});
      let result=await finish(inspectCandidates?{...outcome,inspect_candidates:true}:outcome);
      if(inspectCandidates && result.phase==='inspect-filings'){
        const details=[];
        const remember = filing => {
          const id = plan?.id || documentRetryId;
          pendingOklahomaDocument={id,ein,name,email:credentials.email,device:credentials.device_id,token,outcome,sourceKeys:plan?.source_keys || saved?.sourceKeys,completed:details.slice()};
          clearTimeout(pendingOklahomaTimer);
          pendingOklahomaTimer=setTimeout(()=>{pendingOklahomaDocument=undefined;},600000);
          const comments="Oklahoma returned "+result.filings.length+" matching filings. Aurora read "+details.length+" before the detail deadline. Filing "+filing.id+" remains to be checked.";
          return {...base,reason_code:"OK_CONNECTOR_DEADLINE",comments,source_note:comments,ok_document_retry_id:id};
        };
        const timeout=AbortSignal.timeout(28000);
        const detailSignal=signal?AbortSignal.any([timeout,signal]):timeout;
        for(const filing of result.filings){
          if(!outcome.receipts.some(r=>r.rows.some(row=>row.id===filing.id && row.name===filing.name)) &&
              !(outcome.detail?.identifier===filing.id && outcome.detail?.name===filing.name &&
                outcome.receipts.some(r=>r.rows.some(row=>row.id===filing.id))))
            throw Error('Oklahoma candidate differs from the completed searches.');
          const prior=completed.find(d=>d.identifier===filing.id && d.name===filing.name) ||
            (outcome.detail?.identifier===filing.id && outcome.detail?.name===filing.name ? outcome.detail : null);
          if(prior){details.push(prior);continue;}
          let evidence;
          try{
            evidence=await oklahomaMessage('selected-detail',{id:crypto.randomUUID(),name:filing.name,filing:filing.id,
              legalNameStatus:filing.legalNameStatus,sourceRun:plan?.id || documentRetryId,ein,
              sourceKeys:plan?.source_keys || saved?.sourceKeys},detailSignal,trace);
          }catch(error){
            if(signal?.aborted || !timeout.aborted)throw error;
            return remember(filing);
          }
          if(evidence.phase!=='detail')return remember(filing);
          details.push(evidence.detail);
        }
        result=await finish({...outcome,inspect_candidates:true,candidate_details:details});
        if(result.reason_code==='OK_CERTIFICATE_READ_INCOMPLETE'){
          const idToRead=result.retry_filing_identifier || result.matched_registry_identifier;
          const selected=details.find(d=>d.identifier===idToRead);
          if(selected){
            const id=plan?.id || documentRetryId;
            pendingOklahomaDocument={id,ein,name,email:credentials.email,device:credentials.device_id,
              token,outcome,sourceKeys:plan?.source_keys || saved?.sourceKeys,
              completed:details.filter(d=>d!==selected)};
            clearTimeout(pendingOklahomaTimer);
            pendingOklahomaTimer=setTimeout(()=>{pendingOklahomaDocument=undefined;},600000);
            return {...result,ok_document_retry_id:id};
          }
        }
      }
      trace?.('Oklahoma filing result verified',{state:'OK',elapsed_ms:Math.round(performance.now()-verifyingAt),reason_code:result.reason_code});
      if (result.state!=='OK' || String(result.ein).replace(/\D/g,'')!==ein.replace(/\D/g,'')) {
        throw Error('Oklahoma filing identity changed.');
      }
      return result;
    }
    const saved = pendingOklahomaDocument;
    const resume = documentRetryId && saved?.id === documentRetryId &&
      /^\d{2}-?\d{7}$/.test(ein) && saved.ein.replace('-','') === ein.replace('-','') &&
      saved.name === name && saved.device === credentials.device_id && saved.email === credentials.email;
    if (saved && !resume) { clearTimeout(pendingOklahomaTimer); pendingOklahomaDocument=undefined; }
    if (resume) {
      const prior = saved.outcome?.detail;
      // A document-only retry must give the connector another chance to read
      // the selected filing. Replaying the old response cannot add a missing PDF.
      const reread = saved.sourceKeys?.length && prior && saved.retryDocument;
      if(saved.selected || reread){
        const filing=saved.selected || {id:prior.identifier,name:prior.name,receipts:saved.outcome.receipts};
        trace?.('Oklahoma selected filing recovery started',{state:'OK',filing:filing.id});
        const response=await oklahomaMessage('selected-detail',{id:crypto.randomUUID(),name:filing.name,filing:filing.id,sourceRun:saved.id,ein,sourceKeys:saved.sourceKeys},signal,trace);
        if(response.phase!=='detail' && !prior)
          return {...base,reason_code:'OK_CONNECTOR_DEADLINE',ok_document_retry_id:saved.id,
            comments:'Oklahoma filing '+filing.id+' was selected. Its detail page is still unavailable.'};
        if(response.phase==='detail'){
          saved.outcome={phase:'detail',receipts:filing.receipts,detail:response.detail};
          delete saved.selected;
        }
      }
      trace?.('Oklahoma certificate recovery started',{state:'OK',filing:saved.outcome.detail?.identifier,completed_filings:saved.completed?.length});
      const result=await finishDocument(saved.token,saved.outcome,saved.completed);
      if(result.ok_document_retry_id)return result;
      if (result.reason_code==='OK_CERTIFICATE_READ_INCOMPLETE') {
        saved.retryDocument=true;
        return {...result,ok_document_retry_id:saved.id};
      }
      clearTimeout(pendingOklahomaTimer); pendingOklahomaDocument=undefined;
      return result;
    }
    plan=previous || await api('ok-first-start',{organization_name:name,ein,alternate_names:aliases});
    observePlan?.(plan);
    const request={id:plan.id,name:plan.registry_name || name,terms:plan.terms,sourceRun:plan.id,ein,sourceKeys:plan.source_keys};
    const lookupEnds=performance.now()+25000;
    let response=await oklahomaMessage(previous?'resume':'start',request,signal,trace);
    // Earlier connectors pause after a short notice. Observe the same opened
    // search once more, sharing the original allowance with the first attempt.
    if(response.phase==='verification' && !previous){
      const remaining=Math.floor(lookupEnds-performance.now());
      if(remaining>0){
        const expiry=AbortSignal.timeout(remaining);
        try{
          response=await oklahomaMessage('resume',request,signal?AbortSignal.any([signal,expiry]):expiry);
        }catch(error){
          if(signal?.aborted || !expiry.aborted)throw error;
          response={phase:'source-unavailable',at:'registry lookup'};
        }
      }
    }
    if(response.phase==='verification'){
      // A connector loaded before the automatic-wait update can still return
      // an owned, paused tab. Release it before reporting the incomplete check.
      await oklahomaMessage('cancel',{id:plan.id},signal);
      const comments='Oklahoma returned a verification notice before the search completed. Registration remains unconfirmed.';
      return {...base,status:'Site Not Reachable',comments,source_note:comments,reason_code:'OK_VERIFICATION_INTERRUPTED',
        source_availability:{schema:1,kind:'source_error'}};
    }
    if(response.phase==='connector-deadline'){
      const selected=response.selected;
      if(selected && typeof document!=='undefined' && document.documentElement?.dataset?.ccOkSelectedDetail==='1'){
        pendingOklahomaDocument={id:plan.id,ein,name,email:credentials.email,device:credentials.device_id,token:plan.token,selected,sourceKeys:plan.source_keys};
        clearTimeout(pendingOklahomaTimer);
        pendingOklahomaTimer=setTimeout(()=>{pendingOklahomaDocument=undefined;},600000);
      }
      const step={navigation:'its detail page was opening',reading:'Aurora was waiting for its filing details',capture:'Aurora was capturing the verified filing details'}[response.stage];
      const comments=response.filing && step
        ? 'Aurora selected Oklahoma filing '+response.filing+' and reached its time limit while '+step+'. Registration remains unconfirmed.'
        : 'Aurora reached its Oklahoma connector time limit before it received a verified result. Registration remains unconfirmed.';
      return {...base,comments,source_note:comments,reason_code:'OK_CONNECTOR_DEADLINE',
        ...(pendingOklahomaDocument?.selected && pendingOklahomaDocument.id===plan.id?{ok_document_retry_id:plan.id}:{}),
        ...(response.filing && step?{source_url:'https://business.sos.ok.gov/corp/charityDetail.aspx?id='+response.filing}:{})};
    }
    if(response.phase==='form-no-result' && plan.terms.includes(response.term)){
      const count=response.clicks===2?'twice':'once';
      const comments='Oklahoma returned to the enabled name form. Aurora attempted Search '+count+' for “'+response.term+'” and received no result list. Registration remains unconfirmed.';
      return {...base,reason_code:'OK_FORM_NO_RESULT',comments,source_note:comments};
    }
    if(response.phase==='search-timeout'){
      const comments=response.message+' Registration remains unconfirmed.';
      return {...base,status:'Site Not Reachable',comments,source_note:comments,reason_code:'OK_SEARCH_DEADLINE',
        source_availability:{schema:1,kind:'deadline_exhausted'}};
    }
    if(response.phase==='source-unavailable'){
      const stage=['search form','name form','search results','filing detail'].includes(response.at)?response.at:'registry lookup';
      const progress=response.progress;
      const entries=Array.isArray(progress?.completed)?progress.completed:[];
      const summary=entries.filter(r=>r && plan.terms.includes(r.term) && Number.isInteger(r.count) && r.count>=0)
        .map(r=>r.term+' ('+r.count+' rows'+(Number.isFinite(r.elapsedMs)?', '+(r.elapsedMs/1000).toFixed(1)+'s':'')+')');
      let comments='Oklahoma displayed its verification notice at the '+stage+' when the lookup deadline expired. Registration remains unconfirmed.';
      if(progress && plan.terms.includes(progress.term)){
        comments+=' Completed result pages: '+(summary.join(' / ')||'none')+'.';
        if(stage==='filing detail' && /^\d{1,20}$/.test(progress.filing))comments+=' Selected filing: '+progress.filing+'.';
        else comments+=progress.submitted
          ? ' Aurora clicked Search for “'+progress.term+'”. No result page was confirmed for that term.'
          : ' Awaiting search: '+progress.term+'.';
      }
      return {...base,status:'Site Not Reachable',comments,source_note:comments,reason_code:'OK_VERIFICATION_DEADLINE',
        source_availability:{schema:1,kind:'deadline_exhausted'}};
    }
    const result=await finishDocument(plan.token,response);
    if (result.reason_code==='OK_CERTIFICATE_READ_INCOMPLETE' && response.detail) {
      pendingOklahomaDocument={id:plan.id,ein,name,email:credentials.email,device:credentials.device_id,
        token:plan.token,sourceKeys:plan.source_keys,outcome:response,retryDocument:true};
      clearTimeout(pendingOklahomaTimer);
      pendingOklahomaTimer=setTimeout(()=>{pendingOklahomaDocument=undefined;}, 600000);
      return {...result,ok_document_retry_id:plan.id};
    }
    return result;
  } catch(error) {
    if(signal?.aborted)throw error;
    return {...base,reason_code:error.reasonCode || 'OK_SOURCE_INCOMPLETE',comments:error.message,source_note:error.message};
  }
}
  async function collectOklahomaFirst(states, collect, signal, trace) {
    trace('Oklahoma isolated collector started', {state: 'OK'});
    try {
      await collect('OK');
    } finally {
      if (!signal?.aborted) {
        const remaining = states.filter(state => state !== 'OK');
        trace('Oklahoma isolated collector released', {states: remaining});
        await Promise.all(remaining.map(collect));
      }
    }
  }
