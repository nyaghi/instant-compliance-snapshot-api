function oklahomaMessage(command, request, signal) {
  const callId = crypto.randomUUID();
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
      if(event.source!==window || event.origin!==location.origin || event.data?.channel!=='cc-ok-first-response' || event.data.callId!==callId)return;
      clean();
      const response=event.data.response;
      if(!response || response.error)reject(Error(response?.error || 'No Oklahoma connector response.'));
      else resolve(response);
    };
    const timer=setTimeout(abort,35000);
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
    const response=await oklahomaMessage(previous?'resume':'start',{id:plan.id,name,terms:plan.terms},signal);
    if(response.phase==='verification'){
      const comments='Oklahoma requested browser verification. Open this search, complete the state prompt, then resume here.';
      return {...base,comments,source_note:comments,reason_code:'OK_SEARCH_VERIFICATION_PENDING',ok_first_pass:{id:plan.id,token:plan.token,recovery_token:plan.recovery_token}};
    }
    const result=await api('ok-first-finish',{token:plan.token,outcome:response});
    if(result.state!=='OK' || String(result.ein).replace(/\D/g,'')!==ein.replace(/\D/g,''))throw Error('Oklahoma filing identity changed.');
    return result;
  } catch(error) {
    if(signal?.aborted)throw error;
    return {...base,reason_code:'OK_SOURCE_INCOMPLETE',ok_verified_filing:plan?.recovery_token,comments:error.message,source_note:error.message};
  }
}
