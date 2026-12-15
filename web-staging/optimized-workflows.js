/* Execution transport only; all identity and status decisions stay in the master. */
(() => {
  'use strict';
  if (location.origin !== 'https://staging.compliance-express.com') return;
  async function run(options) {
    const {apiBase, name, ein, states, aliases=[], mode='standard', credentials,
      signal, onResult=()=>{}, externalLookup} = options;
    const results=new Map(), external=states.filter(s=>s==='IL'||s==='GA');
    const evidenceTasks=[];
    const needsIdentity=mode==='sales'&&external.length>0&&aliases.length===0;
    let token=null, externalDone=false, released=false;
    const settledExternal=new Set();
    let progressiveRelease=false, releasedCount=0;
    const requestId=crypto.randomUUID();
    const admissionDeadline=performance.now()+900000;
    const userStop=options.userStop===true;
    let submission=null;
    const missing=state=>({state,ein,organization_name:name,status:'Unable to Confirm',success:false,
      comments:'The state check did not provide a complete response. Registration status remains unconfirmed.'});
    const record=result=>{
      if(signal?.aborted || !states.includes(result.state) || results.has(result.state)) return;
      results.set(result.state,result);onResult(result);
      if(['WI','DC'].includes(result.state) && result.desktop_evidence_request && !result.evidence_url)
        evidenceTasks.push(captureOriginal(result));
    };
    async function call(action,extra={},detached=false) {
      let waitingAt=null;
      for (;;) {
        if(!detached)signal?.throwIfAborted();
        if(options.postRun===true && !detached && action==='start' && performance.now()>=admissionDeadline)
          throw new Error('Recovery admission allowance expired before a new check could start.');
        const timeout=AbortSignal.timeout(detached?10000:25000);
        const response=await fetch(apiBase+'/api/workflow',{method:'POST',
          headers:{'Content-Type':'application/json'},signal:!detached&&signal?AbortSignal.any([signal,timeout]):timeout,
          body:JSON.stringify({...credentials,action,token,...extra})});
        if(!response.ok) {
          if(options.postRun===true && !detached && action==='start' && response.status===409) {
            const detail=await response.json().catch(()=>null);
            if(detail?.code==='WORKFLOW_ADMISSION_BUSY') {
              const remaining=admissionDeadline-performance.now();
              if(remaining<=0)throw new Error('Recovery admission allowance expired before a new check could start.');
              if(waitingAt===null) {
                waitingAt=performance.now();
                window.__CCLabStateTrace?.push({at:Date.now(),stage:'workflow admission waiting',
                  state:states.length===1?states[0]:'',code:'WORKFLOW_ADMISSION_BUSY'});
              }
              await new Promise((resolve,reject)=>{
                const done=()=>{signal?.removeEventListener('abort',stop);resolve();};
                const timer=setTimeout(done,Math.min(1000,remaining));
                const stop=()=>{clearTimeout(timer);signal?.removeEventListener('abort',stop);reject(signal.reason);};
                signal?.addEventListener('abort',stop,{once:true});
                if(signal?.aborted)stop();
              });
              signal?.throwIfAborted();
              if(performance.now()>=admissionDeadline)throw new Error('Recovery admission allowance expired before a new check could start.');
              continue; // Same request identity; no source work was admitted.
            }
          }
          if(response.status===503) {
            const detail=await response.json().catch(()=>null);
            if(detail?.code==='PERFORMANCE_LAB_EXPIRED') {
              const error=new Error(detail.error);
              error.code=detail.code;
              throw error;
            }
          }
          throw new Error('State-check progress is temporarily unavailable ('+response.status+').');
        }
        const data=await response.json();
        if(waitingAt!==null)window.__CCLabStateTrace?.push({at:Date.now(),stage:'workflow admission completed',
          state:states.length===1?states[0]:'',wait_ms:Math.round(performance.now()-waitingAt)});
        return data;
      }
    }
    function sameReviewCandidates(before,after) {
      if(!['WI','DC'].includes(before.state) || !before.desktop_evidence_request?.review_candidate)return false;
      const a=before.identity_review,b=after.identity_review;
      if(!a || !b || typeof b.token!=='string' || !Array.isArray(a.candidates) || !Array.isArray(b.candidates)
          || a.candidates.length!==1 || b.candidates.length!==1 || a.search_complete!==b.search_complete || a.exclusive!==b.exclusive)return false;
      const x=a.candidates[0],y=b.candidates[0];
      return !x.decision && !y.decision && ['id','name','identifier','location','source_url','raw_status','expiration','suggested'].every(k=>x[k]===y[k])
        && /^\/state-snapshots\/[a-f0-9]{64}\.pdf$/.test(y.evidence_url||'');
    }
    const dcPeriodKeys=['status','success','comments','computed_due_date','source_url','renewal_date',
      'renewal_date_type','renewal_date_note','renewal_date_source_url','renewal_date_source_label',
      'renewal_filing_value','renewal_filing_type','renewal_filing_label','renewal_filing_source_url','renewal_filing_note','dc_source_reconciliation'];
    function sameDcPeriod(before,after) {
      const d=before.desktop_evidence_request,p=after.dc_source_reconciliation;
      if(before.state!=='DC'||d?.boss_reconcile_schema!==1||d.review_candidate||before.confirmation_required||before.identity_review
          ||after.confirmation_required||after.identity_review||after.evidence_capture!=='captured'
          ||p?.schema!==1||after.success!==true||typeof after.comments!=='string'||!after.comments)return false;
      const digits=value=>String(value||'').replace(/\D/g,'');
      if(p.ein!==digits(before.ein)||p.ein!==d.ein||p.identifier!==before.matched_registry_identifier||p.identifier!==d.identifier
          ||p.selected_name!==before.matched_registry_name||p.selected_name!==d.name||p.prior_status!==before.status||p.prior_status!==d.prior_status
          ||p.prior_expiration!==d.expiration||p.prior_renewal_date!==before.renewal_date||p.prior_renewal_date!==d.prior_renewal_date
          ||p.prior_comments_sha256!==d.prior_comments_sha256||p.status!==after.status||p.expiration!==after.computed_due_date
          ||p.source_url!==after.source_url||p.captured_at!==after.evidence_captured_at
          ||!Number.isFinite(p.captured_at)||p.captured_at<d.issued_at||p.captured_at>d.expires_at
          ||!['https://boss.dc.gov/licensing/license-details','https://boss.dc.gov/homepage/license-details'].includes(p.source_url)
          )return false;
      const filingKeys=['value','type','label','source_url','note'].map(k=>'renewal_filing_'+k);
      if(p.period_effective_date_retained===true) {
        if(d.prior_renewal_date_type!=='current_effective_date'||before.renewal_date_type!=='current_effective_date'
            ||before.renewal_filing_type!=='current_effective_date'||before.renewal_filing_value!==d.prior_renewal_date
            ||p.expiration!==d.expiration||typeof p.issue_date!=='string'||!/^\d{4}-\d\d-\d\d$/.test(p.issue_date)
            ||p.issue_date>=d.prior_renewal_date||after.status!==before.status
            ||['renewal_date','renewal_date_type','renewal_date_source_url','renewal_date_source_label','renewal_date_note',...filingKeys]
              .some(k=>after[k]!==before[k]))return false;
      } else if(Object.hasOwn(p,'period_effective_date_retained')||p.issue_date!==after.renewal_date
          ||after.renewal_date_type!=='current_issue_date'||after.renewal_date_source_label!=='Issue Date'
          ||after.renewal_filing_value!==p.issue_date||after.renewal_filing_type!=='current_issue_date'
          ||after.renewal_filing_label!=='Current registration issued'||after.renewal_filing_source_url!==p.source_url
          ||typeof after.renewal_date_note!=='string'||!after.renewal_date_note||after.renewal_filing_note!==after.renewal_date_note)return false;
      return ['state','ein','organization_name','matched_registry_identifier','matched_registry_name','raw_status_text','execution_version']
        .every(key=>!Object.hasOwn(after,key)||after[key]===before[key]);
    }
    function sameDcContinuity(before,after) {
      const d=before.desktop_evidence_request,p=after.dc_source_reconciliation,c=d?.corporate_continuity_candidate;
      if(d?.corporate_continuity_schema===2&&p?.identity_method!=='linked_corporate_profile')return false;
      if(before.state!=='DC'||![1,2].includes(d?.corporate_continuity_schema)||d.boss_reconcile_schema||d.review_candidate
          ||before.confirmation_required||before.identity_review||after.confirmation_required||after.identity_review
          ||after.evidence_capture!=='captured'||after.success!==true||p?.schema!==1||p.kind!=='corporate_continuity'
          ||!c||!['Delinquent','Closed / Withdrawn / Canceled'].includes(before.status)
          ||!['Current','Upcoming Filing'].includes(after.status)||typeof after.comments!=='string'||!after.comments)return false;
      const digits=value=>String(value||'').replace(/\D/g,'');
      if(p.ein!==digits(before.ein)||p.ein!==d.ein||p.run_id!==d.run_id
          ||p.prior_identifier!==before.matched_registry_identifier||p.prior_identifier!==d.identifier
          ||p.prior_name!==before.matched_registry_name||p.prior_name!==d.name||p.prior_status!==before.status
          ||p.prior_expiration!==d.expiration||p.identifier!==c.identifier||p.identifier!==after.matched_registry_identifier
          ||p.name!==c.name||p.name!==after.matched_registry_name||p.expiration!==c.expiration
          ||p.expiration!==after.computed_due_date||p.raw_status!=='Active'||p.raw_status!==c.raw_status
          ||p.raw_status!==after.raw_status_text||p.status!==after.status||p.issue_date!==after.renewal_date
          ||!/^\d{4}-\d\d-\d\d$/.test(p.issue_date)||!/^\d{4}-\d\d-\d\d$/.test(p.expiration)
          ||p.issue_date>p.expiration||p.expiration<=d.expiration||!/^[A-Z]\d{6,16}$/.test(p.corporate_record)
          ||p.source_url!==after.source_url||p.captured_at!==after.evidence_captured_at
          ||!Number.isFinite(p.captured_at)||p.captured_at<d.issued_at||p.captured_at>d.expires_at
          ||!['https://boss.dc.gov/licensing/license-details','https://boss.dc.gov/homepage/license-details'].includes(p.source_url)
          ||after.renewal_date_type!=='current_issue_date'||after.renewal_date_source_label!=='Issue Date'
          ||after.renewal_filing_value!==p.issue_date||after.renewal_filing_type!=='current_issue_date'
          ||after.renewal_filing_label!=='Current registration issued'||after.renewal_filing_source_url!==p.source_url
          ||typeof after.renewal_date_note!=='string'||!after.renewal_date_note||after.renewal_filing_note!==after.renewal_date_note)return false;
      return ['state','ein','organization_name','execution_version'].every(k=>!Object.hasOwn(after,k)||after[k]===before[k]);
    }
    function applySavedEvidence(result,saved) {
      const continuity=sameDcContinuity(result,saved),reconciled=sameDcPeriod(result,saved)||continuity;
      if((Object.hasOwn(result.desktop_evidence_request||{},'boss_reconcile_schema')
          ||Object.hasOwn(result.desktop_evidence_request||{},'corporate_continuity_schema'))&&!reconciled)return false;
      for(const key of ['evidence_url','evidence_capture','evidence_captured_at','evidence_metrics','desktop_evidence_timing',
        'search_history_url','search_history_capture','identity_review','review_evidence_context',...(reconciled?dcPeriodKeys:[]),
        ...(continuity?['matched_registry_identifier','matched_registry_name','raw_status_text']:[])])
        if(Object.hasOwn(saved,key))result[key]=saved[key];
      return true;
    }
    async function captureOriginal(result) {
      const started=performance.now();
      const originalReviewToken=result.identity_review?.token;
      let sourceObservation=null, evidencePhase='capture';
      try {
        if(signal?.aborted)return;
        const id=crypto.randomUUID(),channel='cc-owned-source-evidence-v1';
        const captured=await new Promise(resolve=>{
          let timer;
          const cleanup=()=>{clearTimeout(timer);window.removeEventListener('message',receive);signal?.removeEventListener('abort',abort);};
          const cancel=()=>window.postMessage({channel,direction:'cancel',id},location.origin);
          const abort=()=>{cancel();cleanup();resolve({ok:false,reason:'cancelled'});};
          const receive=event=>{
            if(event.source!==window || event.origin!==location.origin || event.data?.channel!==channel || event.data.direction!=='response' || event.data.id!==id)return;
            cleanup();resolve(event.data.result||{ok:false});
          };
          window.addEventListener('message',receive);signal?.addEventListener('abort',abort,{once:true});
          timer=setTimeout(()=>{cancel();cleanup();resolve({ok:false,reason:'capture_timeout'});},result.desktop_evidence_request.deadline_schema===1&&Number.isFinite(result.desktop_evidence_request.expires_at)?Math.max(1,Math.min(300000,result.desktop_evidence_request.expires_at*1000-Date.now())+2000):(result.state==='DC'?62000:77000));
          window.postMessage({channel,direction:'request',id,request:result.desktop_evidence_request},location.origin);
        });
        sourceObservation={phase:'capture',reason:typeof captured.reason==='string'
          && /^[a-zA-Z0-9_.:-]{1,100}$/.test(captured.reason)?captured.reason:'',timing:captured.timing||null};
        if(signal?.aborted || !captured.ok)return;
        evidencePhase='archive_request';
        const response=await fetch(apiBase+'/api/source-evidence',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+credentials.admin_passcode},
          signal:signal?AbortSignal.any([signal,AbortSignal.timeout(6000)]):AbortSignal.timeout(6000),
          body:JSON.stringify({...credentials,token,state:result.state,completion:captured})});
        evidencePhase='archive_decode';
        sourceObservation.http_status=response.status;
        const saved=await response.json();
        evidencePhase='archive_binding';
        if(response.ok && /^\/state-snapshots\/[a-f0-9]{64}\.pdf$/.test(saved.evidence_url||'')
            && (!originalReviewToken || (result.identity_review?.token===originalReviewToken && sameReviewCandidates(result,saved)))){
          applySavedEvidence(result,saved);
        }
        sourceObservation.phase=result.evidence_url?'complete':'archive_rejected';
      } catch(error) {
        sourceObservation={...(sourceObservation||{}),phase:evidencePhase,
          error_type:['TimeoutError','AbortError','TypeError','SyntaxError'].includes(error?.name)?error.name:'Error'};
        /* Evidence failure never replaces the state status. */
      }
      finally {
        result.desktop_evidence_seconds=(performance.now()-started)/1000;
        if(Array.isArray(window.__CCLabStateTrace)){
          window.__CCLabStateTrace.push({at:Date.now(),state:result.state,stage:'desktop evidence completed',
            source_observation:sourceObservation,
            seconds:result.desktop_evidence_seconds,captured:!!result.evidence_url,timing:result.desktop_evidence_timing||null});
          if(window.__CCLabStateTrace.length>2000)window.__CCLabStateTrace.splice(0,window.__CCLabStateTrace.length-2000);
        }
      }
    }
    // A successful archive can outlive its browser acknowledgement. Read the
    // existing workflow once; never repeat a source search or screenshot here.
    async function reconcileSavedEvidence() {
      if (!token || signal?.aborted) return;
      const pending = [...results.values()].filter(r => ['WI','DC'].includes(r.state)
        && r.desktop_evidence_request && !r.evidence_url);
      if (!pending.length) return;
      try {
        const progress = await call('poll');
        for (const result of pending) {
          if (signal?.aborted || result.evidence_url) continue;
          const matches = (progress.results || []).filter(r => r.state === result.state);
          if (matches.length !== 1) continue;
          const saved = matches[0];
          const fields = ['state','ein','organization_name','status','success',
            'matched_registry_identifier','matched_registry_name','raw_status_text',
            'confirmation_required','execution_version'];
          const continuity=sameDcContinuity(result,saved),reconciled=sameDcPeriod(result,saved)||continuity;
          if (!fields.every(k => saved[k] === result[k] || reconciled && k==='status'
              || continuity && ['matched_registry_identifier','matched_registry_name','raw_status_text'].includes(k))) continue;
          if (saved.confirmation_required && !sameReviewCandidates(result,saved)) continue;
          if (saved.evidence_capture !== 'captured' ||
              !/^\/state-snapshots\/[a-f0-9]{64}\.pdf$/.test(saved.evidence_url || '') ||
              !Number.isFinite(saved.evidence_captured_at) ||
              !Number.isFinite(result.desktop_evidence_request.issued_at) ||
              saved.evidence_captured_at < result.desktop_evidence_request.issued_at - 1) continue;
          if(!applySavedEvidence(result,saved))continue;
          if (Array.isArray(window.__CCLabStateTrace)) {
            window.__CCLabStateTrace.push({at:Date.now(),state:result.state,
              stage:'saved evidence reconciled',captured:true});
            if (window.__CCLabStateTrace.length>2000) window.__CCLabStateTrace.splice(0,window.__CCLabStateTrace.length-2000);
          }
        }
      } catch { /* Preserve the original result when persistence is unavailable. */ }
    }
    const cancel=()=>{if(token && !userStop) void call('cancel',{},true).catch(()=>{});};
    async function confirmStop() {
      if (!token && submission) token=(await call('start',submission,true)).token;
      if (token) {
        await call('cancel',{},true);
        const deadline=Date.now()+15000;
        while (true) {
          const progress=await call('poll',{},true);
          if (Number.isFinite(progress.finished)) break;
          if (Date.now()>=deadline) throw new Error('The server has not confirmed the stop.');
          await new Promise(resolve=>setTimeout(resolve,500));
        }
      }
    }
    signal?.throwIfAborted();signal?.addEventListener('abort',cancel,{once:true});
    let connector=Promise.resolve(),connectorStarted=false;
    const startConnector=(names,confirmed=true)=>{
      if(connectorStarted||signal?.aborted)return;
      connectorStarted=true;
      connector=Promise.all(external.map(async state=>{
        try{
          let result=await externalLookup(state,names,signal);
          if(!confirmed&&/^Not Registered/.test(result.status||''))result={...missing(state),
            status_reason:'SALES_IDENTITY_INCOMPLETE',
            comments:'The Sales name-evidence step was incomplete. A negative name-only search cannot confirm non-registration. Run Standard for a full check.'};
          record(result);
        }catch(error){
          if(error?.stopCleanupFailed) stopCleanupFailed=true;
          if(!signal?.aborted)record(missing(state));
        }
        finally{settledExternal.add(state);}
      })).then(()=>{externalDone=true;});
    };
    let stopCleanupFailed=false;
    if(!needsIdentity)startConnector(aliases);
    try {
      if(states.length>external.length||needsIdentity) {
        const payload={organization_name:name,ein,alternate_names:aliases,states,mode,consent:true,request_id:requestId};
        submission=payload;
        let accepted;
        try{accepted=await call('start',payload);}catch(error){
          if(error.code==='PERFORMANCE_LAB_EXPIRED')throw error;
          signal?.throwIfAborted();accepted=await call('start',payload); // same idempotency key
        }
        token=accepted.token;
        if(options.postRun===true && performance.now()>=admissionDeadline) {
          await call('cancel',{},true);
          throw new Error('Recovery admission allowance expired before results could be collected.');
        }
        progressiveRelease=accepted.progressive_external_release===true;
        if(signal?.aborted){cancel();signal.throwIfAborted();}
        let failures=0;
        const deadline=options.postRun===true?admissionDeadline:performance.now()+900000;
        while(performance.now()<deadline) {
          signal?.throwIfAborted();
          if(!progressiveRelease&&externalDone&&!released&&external.length){
            try{await call('release-external');released=true;}catch{signal?.throwIfAborted();}
          }
          let progress;
          const settled_count=settledExternal.size;
          const update=progressiveRelease&&settled_count>releasedCount?{settled_count}:{};
          try{progress=await call('poll',update);releasedCount=settled_count;failures=0;}catch(error){
            signal?.throwIfAborted();if(++failures>=5)throw error;
          }
          if(progress){
            if(needsIdentity&&progress.connector_identity?.ready){
              const identity=progress.connector_identity;
              startConnector(identity.names,identity.confirmed===true);
            }
            for(const result of progress.results)record(result);
            if(progress.finished!==null)break;
          }
          await new Promise(resolve=>setTimeout(resolve,500));
        }
      }
      await connector;
      if(userStop)signal?.throwIfAborted();
      for(const state of states)if(!results.has(state))record(missing(state));
      await Promise.all(evidenceTasks);
      await reconcileSavedEvidence();
      if(userStop)signal?.throwIfAborted();
      return states.map(state=>results.get(state));
    } catch(error) {
      if(userStop && signal?.aborted) {
        const stopped=new Error('Run stopped.');
        stopped.partialResults=states.filter(state=>results.has(state)).map(state=>results.get(state));
        try {
          try { await confirmStop(); } finally { await connector; }
          if(stopCleanupFailed)throw new Error('Browser cleanup was not confirmed.');
          stopped.runStopped=true;
        } catch {
          stopped.message='Stop requested. Cleanup could not be confirmed.';
          stopped.runStopped=false;
        }
        throw stopped;
      }
      cancel();
      if(userStop && token) await call('cancel',{},true).catch(()=>{});
      if(signal?.aborted)throw error;
      if(error.code==='PERFORMANCE_LAB_EXPIRED')throw error;
      await connector;
      for(const state of states)if(!results.has(state))record(missing(state));
      await Promise.all(evidenceTasks);
      await reconcileSavedEvidence();
      return states.map(state=>results.get(state));
    } finally {signal?.removeEventListener('abort',cancel);}
  }
  window.CCOptimized=Object.freeze({run,version:'2026.09.29.1-staging'});
})();
