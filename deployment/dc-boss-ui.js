/* DC BOSS source transport. The server owns search planning, identity and status. */
function dcBossMessage(request,signal) {
  return new Promise((resolve,reject)=>{
    const channel='cc-owned-source-evidence-v1',id=crypto.randomUUID();let timer;
    const cleanup=()=>{clearTimeout(timer);window.removeEventListener('message',receive);signal?.removeEventListener('abort',abort);};
    const cancel=()=>window.postMessage({channel,direction:'cancel',id},location.origin);
    const abort=()=>{cancel();cleanup();reject(new DOMException('DC check stopped.','AbortError'));};
    const receive=event=>{
      if(event.source!==window||event.origin!==location.origin||event.data?.channel!==channel
          ||event.data.direction!=='response'||event.data.id!==id)return;
      cleanup();resolve(event.data.result||{ok:false,request,reason:'source_response_missing'});
    };
    if(signal?.aborted){abort();return;}
    window.addEventListener('message',receive);signal?.addEventListener('abort',abort,{once:true});
    timer=setTimeout(()=>{cancel();cleanup();resolve({ok:false,request,reason:'source_lookup_deadline'});},
      Math.max(1,Math.min(90000,(request.inspection_snapshot_schema===1?request.archive_expires_at:request.expires_at)*1000-Date.now())));
    window.postMessage({channel,direction:'request',id,request},location.origin);
  });
}

async function dcBossLookup({apiBase,credentials,name,ein,aliases=[],signal,trace}) {
  const base={state:'DC',ein,organization_name:name,status:'Unable to Confirm',success:false,
    source_url:'https://boss.dc.gov/business/business-license-search',
    reason_code:'DC_BOSS_EVIDENCE_INCOMPLETE',dc_discovery_source:'dc-boss-discovery-v1',
    comments:'DC BOSS did not complete its charitable-license check. No registration status was established.'};
  const api=async(action,payload)=>{
    signal?.throwIfAborted();
    const timeout=AbortSignal.timeout(12000);
    const response=await fetch(apiBase+'/api/final-four-connector',{method:'POST',
      headers:{'Content-Type':'application/json','Authorization':'Bearer '+credentials.admin_passcode},
      signal:signal?AbortSignal.any([signal,timeout]):timeout,
      body:JSON.stringify({...credentials,action,...payload})});
    const data=await response.json();
    if(!response.ok){
      const error=Error(data.error||'DC source evidence could not be verified.');
      error.dcAction=action;
      error.dcDiagnostic=/^DC_[A-Z_]{1,60}$/.test(data.diagnostic_code||'')?data.diagnostic_code:'DC_API_RESPONSE_FAILED';
      throw error;
    }
    return data;
  };
  const bound=row=>row?.state==='DC'&&String(row.ein).replace(/\D/g,'')===String(ein).replace(/\D/g,'')
    &&row.organization_name===name&&row.dc_discovery_source==='dc-boss-discovery-v1';
  let result=null;
  try{
    const plan=await api('dc-boss-start',{mode:'standard',organization_name:name,ein,alternate_names:aliases});
    if(plan.request?.state!=='DC'||plan.request.name!==name||plan.request.ein!==String(ein).replace(/\D/g,''))
      throw Error('DC source request identity changed.');
    trace?.('DC BOSS discovery started',{state:'DC',terms:plan.request.terms});
    const searched=await dcBossMessage(plan.request,signal);
    trace?.('DC BOSS discovery observed',{state:'DC',ok:searched.ok===true,reason:searched.reason||'',completed_searches:searched.completed_searches??searched.receipts?.length??0,queue_seconds:searched.timing?.queue_seconds,active_seconds:searched.timing?.active_seconds});
    let response=await api('dc-boss-search',{token:plan.token,outcome:searched});
    if(response.phase==='inspect'){
      const requests=response.requests||[response.request],batches=[];
      if(!Array.isArray(requests)||!requests.length||requests.length>5
         ||requests.some(r=>r?.state!=='DC'||r.name!==name||r.ein!==String(ein).replace(/\D/g,'')
           ||!Array.isArray(r.targets)||!r.targets.length||r.targets.length>20))throw Error('DC inspection plan changed.');
      trace?.('DC BOSS license inspection started',{state:'DC',records:requests.reduce((n,r)=>n+r.targets.length,0),batches:requests.length});
      for(const request of requests){
        const observed=await dcBossMessage(request,signal);batches.push(observed);
        trace?.('DC BOSS inspection observed',{state:'DC',batch:batches.length,batches:requests.length,ok:observed.ok===true,reason:observed.reason||'',completed_details:observed.completed_details??observed.details?.length??0,queue_seconds:observed.timing?.queue_seconds,active_seconds:observed.timing?.active_seconds,inspection_handoff_reused:observed.timing?.inspection_handoff_reused});
        if(observed.ok!==true)break;
      }
      response=await api('dc-boss-finish',{token:response.token,outcome:response.requests?{inspection_batches:batches}:batches[0]});
    }
    if(!bound(response.result))throw Error('DC verified result identity changed.');
    result=response.result;
    if(response.phase==='capture'){
      const captures=[];
      for(const request of response.requests){
        signal?.throwIfAborted();
        if(request.inspection_snapshot_schema===1
            ?request.archive_expires_at*1000-Date.now()<1000
            :request.expires_at*1000-Date.now()<8000)break;
        const capture=await dcBossMessage(request,signal);
        if(capture.ok)captures.push(capture);
        trace?.('DC BOSS original evidence observed',{state:'DC',identifier:request.identifier,captured:capture.ok===true,reason:capture.reason||'',queue_seconds:capture.timing?.queue_seconds,active_seconds:capture.timing?.active_seconds,inspection_handoff_reused:capture.timing?.inspection_handoff_reused,remaining_at_start_seconds:Number.isFinite(capture.navigation_started_at)?request.expires_at-capture.navigation_started_at:undefined});
      }
      if(captures.length){
        const saved=await api('dc-boss-capture',{token:response.token,completions:captures});
        if(!bound(saved.result)||saved.result.status!==result.status
            ||saved.result.matched_registry_identifier!==result.matched_registry_identifier)
          throw Error('DC original evidence changed the verified status or identity.');
        result=saved.result;
      }
    }
    trace?.('DC BOSS lookup completed',{state:'DC',status:result.status,evidence:!!result.evidence_url});
    return result;
  }catch(error){
    signal?.throwIfAborted();
    trace?.('DC BOSS source incomplete',{state:'DC',reason:error?.name||'Error',
      action:error?.dcAction||'',diagnostic_code:error?.dcDiagnostic||''});
    // A failed optional image/archive cannot discard a completed master result.
    return result||{...base,source_note:base.comments};
  }
}
