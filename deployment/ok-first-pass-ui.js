function oklahomaMessage(command, request, signal) {
  const callId = crypto.randomUUID();
  const started=performance.now();
  let filingOpened=false;
  return new Promise((resolve, reject) => {
    const clean = () => {
      clearTimeout(timer);
      window.removeEventListener('message',receive);
      signal?.removeEventListener('abort',abort);
    };
    const abort = () => {
      window.postMessage({channel:'cc-ok-first-request', callId:crypto.randomUUID(), command:'cancel',id:request.id},location.origin);
      clean();
      reject(Error('Oklahoma check stopped.'));
    };
    const receive = event => {
      if(event.source!==window || event.origin!==location.origin || event.data?.callId!==callId)return;
      if(event.data.channel==='cc-ok-filing-opened' && command==='start' && !filingOpened){
        filingOpened=true;
        // Retain the original 35 seconds unless a selected filing needs longer.
        // Leave room for 22 seconds of observation, six for capture, and delivery.
        const elapsed=performance.now()-started;
        const remaining=Math.min(60000-elapsed,Math.max(35000-elapsed,30000));
        clearTimeout(timer);
        timer=setTimeout(abort,Math.max(0,remaining));
        return;
      }
      if(event.data.channel!=='cc-ok-first-response')return;
      clean();
      const response=event.data.response;
      if(response?.error && /^Oklahoma did not finish loading the (search form|name form|search results) within the lookup deadline\.$/.test(response.error)){
        resolve({phase:'search-timeout',message:response.error});
      }else if(!response || response.error){
        reject(Error(response?.error || 'No Oklahoma connector response.'));
      }else resolve(response);
    };
    let timer=setTimeout(abort,35000);
    if(signal?.aborted){abort();return;}
    window.addEventListener('message',receive);
    signal?.addEventListener('abort',abort,{once:true});
    window.postMessage({...request,channel:'cc-ok-first-request',callId,command},location.origin);
  });
}

async function oklahomaLookup({apiBase,credentials,name,ein,aliases,signal}, previous) {
  async function api(action, payload) {
    const timeout=AbortSignal.timeout(40000);
    const response=await fetch(apiBase+'/api/final-four-connector',{method:'POST',
      headers:{'Content-Type':'application/json','Authorization':'Bearer '+credentials.admin_passcode},
      signal:signal?AbortSignal.any([timeout,signal]):timeout,
      body:JSON.stringify({...credentials,...payload,action})});
    const value=await response.json();
    if(!response.ok)throw Error(value.error || 'Oklahoma filing could not be verified.');
    return value;
  }
  const base={state:'OK',ein,organization_name:name,status:'Unable to Confirm',success:false,
    source_url:'https://business.sos.ok.gov/corp/charityInquiryFind.aspx'};
  let plan=previous;
  try {
    plan=previous || await api('ok-first-start',{organization_name:name,ein,alternate_names:aliases});
    const request={id:plan.id,name,terms:plan.terms};
    const lookupEnds=performance.now()+25000;
    let response=await oklahomaMessage(previous?'resume':'start',request,signal);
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
    const result=await api('ok-first-finish',{token:plan.token,outcome:response});
    if(result.state!=='OK' || String(result.ein).replace(/\D/g,'')!==ein.replace(/\D/g,''))throw Error('Oklahoma filing identity changed.');
    return result;
  } catch(error) {
    if(signal?.aborted)throw error;
    return {...base,reason_code:'OK_SOURCE_INCOMPLETE',comments:error.message,source_note:error.message};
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
