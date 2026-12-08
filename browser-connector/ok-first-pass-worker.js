// One state-owned search per request. Only a tab created for that request can be used.
(() => {
  const origin='https://charityclarity-final-four-29-2.onrender.com';
  const search='https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
  const detail='https://business.sos.ok.gov/corp/charityDetail.aspx?id=';
  const key=id=>'ok-first:'+id;
  const busy=new Map();
  const admission=new Map();
  const normalize=s=>s.trim().toLowerCase().replace(/[^a-z0-9]/g,'');
  function filingNameKey(name){
    const words=name.toLowerCase().match(/[a-z0-9]+/g)||[];
    if(words.length>=3 && ['inc','incorporated'].includes(words[words.length-1]))words.pop();
    return words.join('');
  }
  async function cleanup(run) {
    if (chrome.alarms) await chrome.alarms.clear(key(run.id));
    await chrome.storage.session.remove(key(run.id));
    const tab=await chrome.tabs.get(run.tabId).catch(()=>null);
    if(tab && (tab.url===search || tab.pendingUrl===search || (run.selected && tab.url===detail+run.selected)))
      await chrome.tabs.remove(run.tabId).catch(()=>{});
  }
  async function observe(run) {
    const tab=await chrome.tabs.get(run.tabId);
    // On the selected detail only, the complete filing card may already be
    // readable while unrelated resources are loading. Its reader checks the
    // exact URL, filing number, name and full history again during capture.
    if(tab.pendingUrl && tab.pendingUrl!==tab.url)return null;
    if(tab.status==='loading' && !(run.selected && tab.url===detail+run.selected))return null;
    if(tab.url===search)return chrome.tabs.sendMessage(tab.id,{action:'ok-public-form',command:'inspect',firstSearch:run.submitted===true,term:run.submitted?run.terms[run.index]:undefined},{frameId:0}).catch(()=>null);
    if(run.selected && tab.url===detail+run.selected) {
      const read=await chrome.tabs.sendMessage(tab.id,{action:'ok-read-verified-detail'},{frameId:0}).catch(()=>null);
      if(read?.result)return {phase:'detail',record:read.result};
      if(read?.verification)return {phase:'verification'};
    } else if(tab.url && tab.url!=='about:blank')throw Error('The Oklahoma tab left the selected search.');
    return null;
  }
  async function wait(run, phases, deadline, quickRejection=false, verificationDeadline=deadline) {
    let last=null;
    // Navigation can finish after the polling deadline with the actual filing
    // already on screen. Inspect that selected document once before timing out.
    let firstDetail=phases.includes('detail');
    const readingResults=run.submitted && phases.includes('rows');
    let finalRead=false;
    while(!run.stopped && (firstDetail || Date.now()<deadline || finalRead)) {
      const atLimit=Date.now()>=deadline;
      finalRead=false;
      firstDetail=false;
      const page=await observe(run);
      last=page;
      if(readingResults && page && run.termTiming){
        const timing=run.termTiming,dom=page.firstDom||{};
        for(const field of ['attached','notice','cleared','visible','refused','cancelled','postNavigation','retried','clickEvent','retryClickEvent']){
          const t=dom[field];
          if(Number.isFinite(t) && t>=timing.clicked && t<=Date.now())timing[field] ??= t;
        }
        if(page.phase==='verification')timing.notice ??= Date.now();
        if(timing.notice && page.phase!=='verification')timing.cleared ??= Date.now();
        if(page.phase==='rows'||page.phase==='empty')timing.read ??= Date.now();
        timing.last=Date.now();
        timing.lastPhase=page.phase;
      }
      if(quickRejection && readingResults && page?.phase==='name' && page.retryReady && !run.retried)return {...page,phase:'retry-ready'};
      if(page?.phase==='changed-name')throw Error('The Oklahoma name field changed after submission. The original search could not be verified.');
      if(page?.phase==='verification') {
        // A wait notice may clear in this same tab. Only an explicitly
        // declined submission takes the existing single-retry branch.
        if(quickRejection && page.rejected)return page;
        deadline=Math.max(deadline,verificationDeadline);
      } else {
        if(page && (phases.includes(page.phase) || page.phase==='incomplete'))return page;
      }
      if(readingResults && !atLimit)finalRead=true;
      if(Date.now()<deadline)await new Promise(resolve=>setTimeout(resolve,readingResults?Math.min(200,deadline-Date.now()):200));
    }
    if(!run.stopped && last?.phase==='verification')return last;
    if(!run.stopped && readingResults && last?.phase==='name')return {phase:'form-no-result'};
    if(run.stopped)throw Error('Oklahoma check stopped.');
    const stage=phases.includes('detail')?'filing '+run.selected:
      phases.includes('choose')?'search form':phases.includes('rows')?'search results':'name form';
    throw Error('Oklahoma did not finish loading the '+stage+' within the lookup deadline.');
  }
  async function act(run,command,term) {
    const result=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command,term,firstSearch:command==='submit'},{frameId:0});
    if(result?.phase!=='dispatched')throw Error('Oklahoma did not accept the '+command+' action.');
    if(command==='submit'){
      Object.assign(run.termTiming,{clicked:result.clicked||Date.now(),clicks:1,...(result.clickEvent?{clickEvent:result.clickEvent}:{}),...(result.postNavigation?{postNavigation:result.postNavigation}:{})});
    }
  }
  async function perform(run,resume) {
    const started=Date.now();
    const deadline=started+25000;
    const completed=run.receipts.map(r=>({term:r.term,count:r.rows.length}));
    function unavailable(at) {
      return {phase:'source-unavailable',at,progress:{
        completed,term:run.terms[run.index],submitted:run.submitted===true,
        filing:run.selected||null,elapsedMs:Date.now()-started
      }};
    }
    for(;run.index<run.terms.length;run.index++) {
      const term=run.terms[run.index];
      run.termTiming=run.timings[run.index] ||= {opened:Date.now(),clicks:0};
      let responseDeadline=deadline;
      if(!run.selected){
        if(!resume && run.index)await chrome.tabs.update(run.tabId,{url:search});
        const firstOpening=!resume && run.index===0 && !run.submitted && !run.receipts.length;
        let page=await wait(run,resume?['choose','name','rows','empty']:
          firstOpening?['choose','name','gateway-error']:['choose','name'],deadline);
        // The initial GET can return a gateway error before there is any form to submit.
        if(firstOpening && page.phase==='gateway-error'){
          await chrome.tabs.reload(run.tabId);
          page=await wait(run,['choose','name'],deadline);
        }
        if(page.phase==='verification')return unavailable('search form');
        if(page.phase==='choose'){await act(run,'choose');page=await wait(run,['name'],deadline);}
        if(page.phase==='verification')return unavailable('name form');
        let submittedHere=false;
        if(page.phase==='name'){
          if(run.submitted && !run.rejected)throw Error('The original Oklahoma submission is unconfirmed.');
          if(run.retried && run.submitted)throw Error('Oklahoma did not accept the retried search.');
          if(run.submitted)run.retried=true;
          run.termTiming.ready=Date.now();
          await act(run,'submit',term);submittedHere=true;run.submitted=true;run.rejected=false;
          // Two complete result pages can use most of the shared 25 seconds.
          // Only observe the already-submitted final query during this allowance.
          if(run.terms.length===3 && run.index===2 && run.receipts.length===2){
            responseDeadline=Math.min(deadline+8000,Math.max(deadline,Date.now()+11000));
          }
          page=await wait(run,['rows','empty'],responseDeadline,true);
        }
        const briefRefusal=page.phase==='retry-ready';
        if((briefRefusal || page.phase==='verification' && page.rejected) && !run.retried && submittedHere && Date.now()<responseDeadline) {
          run.rejected=true;
          // Wait for the state's ordinary form or its results. The wait notice
          // can outlast ten seconds, and the state may deliver rows on its own.
          page=briefRefusal?{phase:'name'}:await wait(run,['name','rows','empty'],responseDeadline);
          if(page.phase==='name'){
            if(Date.now()>=responseDeadline)throw Error('The Oklahoma name form returned after the lookup deadline.');
            const retry=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command:'retry-rejected',term,firstSearch:true,requireRefusal:briefRefusal},{frameId:0});
            if(retry?.phase==='dispatched'){
              run.retried=true;
              if(run.termTiming){
                run.termTiming.clicks=2;run.termTiming.retried=retry.clicked||Date.now();
                if(retry.clickEvent)run.termTiming.retryClickEvent=retry.clickEvent;
                if(retry.postNavigation)run.termTiming.postNavigation=retry.postNavigation;
              }
              // The state cleared its notice and accepted the ordinary form again.
              // Keep the final term within its existing window. Other terms retain their five-second grace.
              if(responseDeadline===deadline)responseDeadline=Math.min(deadline+5000,Math.max(deadline,Date.now()+5000));
              page=await wait(run,['rows','empty'],responseDeadline);
            }else if(retry?.phase==='name'){
              throw Error('Oklahoma cleared its notice but the original search could not be resubmitted.');
            }else if(retry?.phase==='rows' || retry?.phase==='empty' || retry?.phase==='incomplete'){
              page=retry;
            }else{
              // The form changed between observation and dispatch. Watch the
              // original request without submitting a second time.
              page=await wait(run,['rows','empty'],responseDeadline);
            }
          }
        }
        if(page.phase==='verification' && Date.now()<responseDeadline)
          page=await wait(run,['rows','empty'],responseDeadline);
        if(page.phase==='verification')return unavailable('search results');
        if(page.phase==='form-no-result')return {phase:'form-no-result',term,clicks:run.termTiming?.clicks||1};
        if(!['rows','empty'].includes(page.phase))throw Error('Oklahoma returned an unreadable result grid.');
        const rows=page.rows||[];
        const matches=rows.filter(row=>filingNameKey(row.name)===filingNameKey(run.name));
        run.receipts.push({term,phase:page.phase,paged:!!page.paged,rows,assisted:resume && !submittedHere});
        completed.push({term,count:rows.length,elapsedMs:Date.now()-started});
        resume=false;run.submitted=false;run.rejected=false;run.retried=false;
        if(!matches.length)continue;
        if(matches.length!==1)throw Error('Oklahoma returned competing records with the same name. Confirm the filing identity.');
        run.selected=matches[0].id;
        run.selectedName=matches[0].name;
        // Notify the owner before navigation, which can itself stall.
        chrome.tabs.sendMessage(run.owner,{action:'ok-filing-opened',id:run.id,filing:run.selected},{frameId:0}).catch(()=>{});
        await chrome.tabs.update(run.tabId,{url:detail+run.selected});
      }
      const openedAt=Date.now();
      function reportStage(stage){
        chrome.tabs.sendMessage(run.owner,{action:'ok-detail-stage',id:run.id,filing:run.selected,stage},{frameId:0}).catch(()=>{});
      }
      reportStage('reading');
      const detailDeadline=Math.min(responseDeadline+3000,Math.max(responseDeadline,openedAt+12000));
      // The official detail can release its filing history without any user action.
      // Start the allowance once per selected filing, never once per observation.
      const verificationDeadline=Math.min(deadline+27000,openedAt+22000);
      const page=await wait(run,['detail'],detailDeadline,false,verificationDeadline);
      if(page.phase==='verification')return unavailable('filing detail');
      if(!page.record || page.record.identifier!==run.selected || normalize(page.record.name)!==normalize(run.selectedName||run.name))
        throw Error('The Oklahoma detail differs from the selected result.');
      reportStage('capture');
      const captured=await captureOklahomaDetail(run.tabId,page.record);
      return {phase:'detail',detail:captured.result,receipts:run.receipts};
    }
    return {phase:'complete',receipts:run.receipts};
  }
  chrome.alarms?.onAlarm.addListener(async alarm=>{
    if(!alarm.name.startsWith('ok-first:'))return;
    const run=(await chrome.storage.session.get(alarm.name))[alarm.name];
    if(run && run.expires<=Date.now() && !busy.has(run.id))await cleanup(run);
  });
  chrome.runtime.onMessage.addListener((m,sender,reply)=>{
    if(m?.action==='ok-first-observer-ready'){
      if(sender.id===chrome.runtime.id && sender.frameId===0 && sender.url===search)
        reply([...busy.values()].some(run=>run.tabId===sender.tab?.id && run.submitted && !run.selected && !run.stopped));
      return;
    }
    if(m?.action!=='ok-first-pass'||sender.id!==chrome.runtime.id||!sender.tab||sender.frameId!==0||new URL(sender.url).origin!==origin)return;
    const claiming=m.command==='start' || m.command==='resume';
    if(claiming && admission.has(m.id)){reply({error:'This Oklahoma search is already running.'});return;}
    const claim={cancelled:false};
    if(claiming)admission.set(m.id,claim);
    if(m.command==='cancel' && admission.get(m.id)?.owner===sender.tab.id)admission.get(m.id).cancelled=true;
    claim.owner=sender.tab.id;
    async function handle(){
      if(typeof m.id!=='string'||!/^[-a-f0-9]{36}$/.test(m.id))throw Error('Invalid Oklahoma request.');
      let run=busy.get(m.id)||(await chrome.storage.session.get(key(m.id)))[key(m.id)];
      if(run && run.owner!==sender.tab.id)throw Error('This Oklahoma search belongs to another tab.');
      if(m.command==='cancel'){if(run){run.stopped=true;await cleanup(run);}return {phase:'stopped'};}
      if(run && run.expires<Date.now()){await cleanup(run);throw Error('The Oklahoma search expired.');}
      if(m.command==='open' && run){await chrome.tabs.update(run.tabId,{active:true});return {phase:'verification'};}
      if(busy.has(m.id))throw Error('This Oklahoma search is already running.');
      if(m.command==='resume' && run){/* Continue in the verified tab. */}
      else if(m.command==='start' && !run && typeof m.name==='string' && m.name.trim() && m.name.length<=300 &&
        Array.isArray(m.terms) && m.terms.length && m.terms.length<=40 && m.terms.every(s=>typeof s==='string' && s.trim() && s.length<=300)){
        run={id:m.id,owner:sender.tab.id,name:m.name,terms:m.terms,selected:'',index:0,receipts:[],expires:Date.now()+600000};
        const tab=await chrome.tabs.create({url:search,windowId:sender.tab.windowId,active:false});
        run.tabId=tab.id;
      }else throw Error('Invalid Oklahoma search or expired verification.');
      if(claim.cancelled){await cleanup(run);return {phase:'stopped'};}
      run.timings ||= [];
      const withTiming=out=>{
        const [first,...following]=run.timings;
        return first?{...out,firstSearch:{...first,following}}:out;
      };
      busy.set(m.id,run);
      try{
        const out=await perform(run,m.command==='resume');
        if(out.phase!=='verification')await cleanup(run);
        return withTiming(out);
      }catch(err){await cleanup(run);return withTiming({error:err.message||'Oklahoma check failed.'});}finally{busy.delete(m.id);}
    }
    handle().then(reply,err=>reply({error:err.message||'Oklahoma check failed.'})).finally(()=>{if(claiming)admission.delete(m.id);});return true;
  });
})();
