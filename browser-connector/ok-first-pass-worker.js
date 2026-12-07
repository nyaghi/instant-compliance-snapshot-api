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
    if(tab.status==='loading')return null;
    if(tab.url===search)return chrome.tabs.sendMessage(tab.id,{action:'ok-public-form',command:'inspect'},{frameId:0}).catch(()=>null);
    if(run.selected && tab.url===detail+run.selected) {
      const read=await chrome.tabs.sendMessage(tab.id,{action:'ok-read-verified-detail'},{frameId:0}).catch(()=>null);
      if(read?.result)return {phase:'detail',record:read.result};
      if(read?.verification)return {phase:'verification'};
    } else if(tab.url && tab.url!=='about:blank')throw Error('The Oklahoma tab left the selected search.');
    return null;
  }
  async function wait(run, phases, deadline, quickRejection=false) {
    let last=null;
    while(Date.now()<deadline && !run.stopped) {
      const page=await observe(run);
      last=page;
      if(page?.phase==='verification') {
        // A wait notice may clear in this same tab. Only an explicitly
        // declined submission takes the existing single-retry branch.
        if(quickRejection && page.rejected)return page;
      } else {
        if(page && (phases.includes(page.phase) || page.phase==='incomplete'))return page;
      }
      await new Promise(resolve=>setTimeout(resolve,200));
    }
    if(!run.stopped && last?.phase==='verification')return last;
    throw Error(run.stopped?'Oklahoma check stopped.':'Oklahoma did not return a completed response within the lookup deadline.');
  }
  async function act(run,command,term) {
    const result=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command,term},{frameId:0});
    if(result?.phase!=='dispatched')throw Error('Oklahoma did not accept the '+command+' action.');
  }
  async function perform(run,resume) {
    const deadline=Date.now()+25000;
    for(;run.index<run.terms.length;run.index++) {
      const term=run.terms[run.index];
      if(!run.selected){
        if(!resume && run.index)await chrome.tabs.update(run.tabId,{url:search});
        let page=await wait(run,resume?['choose','name','rows','empty']:['choose','name'],deadline);
        if(page.phase==='verification')return {phase:'source-unavailable',at:'search form'};
        if(page.phase==='choose'){await act(run,'choose');page=await wait(run,['name'],deadline);}
        if(page.phase==='verification')return {phase:'source-unavailable',at:'name form'};
        let submittedHere=false;
        if(page.phase==='name'){
          if(run.submitted && !run.rejected)throw Error('The original Oklahoma submission is unconfirmed.');
          if(run.retried && run.submitted)throw Error('Oklahoma did not accept the retried search.');
          if(run.submitted)run.retried=true;
          await act(run,'submit',term);submittedHere=true;run.submitted=true;run.rejected=false;
          page=await wait(run,['rows','empty'],deadline,true);
        }
        if(page.phase==='verification' && page.rejected && !run.retried && submittedHere) {
          run.rejected=true;
          // The source explicitly declined this submission and invited another attempt.
          // Give the normal form time, then recheck its state before a single submit.
          const until=Math.min(deadline-2000,Date.now()+10000);
          while(Date.now()<until && page?.phase==='verification' && !run.stopped) {
            await new Promise(resolve=>setTimeout(resolve,250));
            page=await observe(run) || page;
          }
          if(run.stopped)throw Error('Oklahoma check stopped.');
          if((page?.rejected || page?.phase==='name') && Date.now()<deadline-1000) {
            const retry=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command:'retry-rejected',term},{frameId:0});
            if(retry?.phase==='dispatched') {
              run.retried=true;
              page=await wait(run,['rows','empty'],deadline);
            } else if (retry?.phase==='name') {
              throw Error('Oklahoma cleared its notice but the original search could not be resubmitted.');
            } else if (retry?.phase==='rows' || retry?.phase==='empty') {
              page=retry;
            }
          }
        }
        if(page.phase==='verification' && Date.now()<deadline)
          page=await wait(run,['rows','empty'],deadline);
        if(page.phase==='verification')return {phase:'source-unavailable',at:'search results'};
        if(!['rows','empty'].includes(page.phase))throw Error('Oklahoma returned an unreadable result grid.');
        const rows=page.rows||[];
        const matches=rows.filter(row=>filingNameKey(row.name)===filingNameKey(run.name));
        run.receipts.push({term,phase:page.phase,paged:!!page.paged,rows,assisted:resume && !submittedHere});
        resume=false;run.submitted=false;run.rejected=false;run.retried=false;
        if(!matches.length)continue;
        if(matches.length!==1)throw Error('Oklahoma returned competing records with the same name. Confirm the filing identity.');
        run.selected=matches[0].id;
        run.selectedName=matches[0].name;
        await chrome.tabs.update(run.tabId,{url:detail+run.selected});
      }
      const page=await wait(run,['detail'],deadline);
      if(page.phase==='verification')return {phase:'source-unavailable',at:'filing detail'};
      if(!page.record || page.record.identifier!==run.selected || normalize(page.record.name)!==normalize(run.selectedName||run.name))
        throw Error('The Oklahoma detail differs from the selected result.');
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
      busy.set(m.id,run);
      try{
        const out=await perform(run,m.command==='resume');
        if(out.phase!=='verification')await cleanup(run);
        return out;
      }catch(err){await cleanup(run);throw err;}finally{busy.delete(m.id);}
    }
    handle().then(reply,err=>reply({error:err.message||'Oklahoma check failed.'})).finally(()=>{if(claiming)admission.delete(m.id);});return true;
  });
})();
