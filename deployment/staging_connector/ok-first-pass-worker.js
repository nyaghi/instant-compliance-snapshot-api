// One state-owned search per request. Only a tab created for that request can be used.
(() => {
  const origin='https://charityclarity-final-four-29-2.onrender.com';
  const search='https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
  const detail='https://business.sos.ok.gov/corp/charityDetail.aspx?id=';
  const key=id=>'ok-first:'+id;
  const busy=new Map();
  const admission=new Map();
  const normalize=s=>s.trim().toLowerCase().replace(/[^a-z0-9]/g,'');
  function verifiedFormerName(run, record) {
    // The former search row must be linked by this selected card's own history.
    if (run.selectedLegalNameStatus !== 'legal former' ||
        record.url !== detail + run.selected || !Array.isArray(record.name_history) ||
        !record.name_history.length || record.name_history.length > 200) return false;
    const history = record.name_history;
    if (history.some(r => !r || ['name','type','status','date'].some(k =>
        typeof r[k] !== 'string' || !r[k].trim() || r[k].length > 500))) return false;
    const current = history.filter(r => r.type.toLowerCase() === 'legal' && r.status.toLowerCase() === 'in use');
    return current.length > 0 && current.every(r => normalize(r.name) === normalize(record.name)) &&
      history.some(r => r.type.toLowerCase() === 'legal' && r.status.toLowerCase() === 'former' &&
        normalize(r.name) === normalize(run.selectedName));
  }
  function filingNameKey(name){
    const words=name.toLowerCase().match(/[a-z0-9]+/g)||[];
    if(words.length>=3 && ['inc','incorporated'].includes(words[words.length-1]))words.pop();
    if (words.length >= 3 && words[0] === 'the') words.shift();
    else if (words.length >= 3 && words[words.length - 1] === 'the') words.pop();
    return words.join('');
  }
  async function readSourceOriginals(run, record) {
    if (!run.sourceRun || !record.rows?.length) return [];
    const eligible = record.rows.filter(row => !(row.type === 'Trade Name Report' &&
      String(row.pages) === '0' && Date.parse(row.date) > Date.now()));
    const dated = eligible.map(row => Date.parse(row.date));
    if (dated.some(value => !Number.isFinite(value))) return [];
    const latest = Math.max(...dated);
    const rows = eligible.filter((_, i) => dated[i] === latest);
    const renewal = row => ['Renewal Registration', 'Renewal Registration - EZ'].includes(row.type);
    if (rows.length === 1) {
      if (!renewal(rows[0]) && !['Application for Registration', 'Application for Registration - EZ'].includes(rows[0].type)) return [];
    } else if (rows.length !== 2 || !rows.every(renewal) || rows[0].document === rows[1].document) return [];
    const key = await okSourceEnrollmentKey();
    if (!run.sourceKeys.includes(key)) return [];
    const {privateKey} = await okSourceKeyPair();
    const history = record.rows.map(r => [r.document, r.type, r.date, r.pages]);
    const results = await Promise.all(rows.map(async row => {
      const original = await chrome.tabs.sendMessage(run.tabId, {action:'ok-read-linked-original',
        filing:record.identifier, document:row.document, expected:{name:record.name, status:record.status,
        ein:record.ein, address:record.address, rows:record.rows,
        ...(record.name_history ? {name_history:record.name_history} : {})}}, {frameId:0}).catch(() => null);
      if (original?.document !== row.document || typeof original?.base64 !== 'string') return null;
      const raw = Uint8Array.from(atob(original.base64), c => c.charCodeAt(0));
      const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', raw));
      const fields = ['ok-source-v1', run.sourceRun, run.ein, record.identifier, record.url, record.name,
        record.status, record.ein || '', record.address || '', history, row.document, Array.from(digest, b => b.toString(16).padStart(2, '0')).join('')];
      const sig = await crypto.subtle.sign({name:'ECDSA', hash:'SHA-256'}, privateKey,
        new TextEncoder().encode(JSON.stringify(fields)));
      return {...original, key, signature:btoa(String.fromCharCode(...new Uint8Array(sig)))};
    }));
    return results.filter(Boolean);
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
    if (run.index === 0 && tab.url === 'about:blank' && tab.pendingUrl === search && !run.submitted && !run.selected)
      return {phase:'initial-navigation-pending'};
    if(tab.pendingUrl && tab.pendingUrl!==tab.url)return null;
    if(tab.status==='loading' && !(run.selected && tab.url===detail+run.selected)) {
      if(tab.url===search && run.resetDispatched && !run.submitted && !run.selected){
        const form=await chrome.tabs.sendMessage(tab.id,{action:'ok-public-form',command:'inspect'},{frameId:0}).catch(()=>null);
        if(['choose','name','verification'].includes(form?.phase))return form;
      }
      // A native pager POST can finish its grid while unrelated resources keep
      // Chrome's tab marked loading. Admit only the exact consecutive page
      // requested by this owned lookup; an old grid cannot advance the chain.
      if(tab.url===search && run.submitted && !run.selected && run.pageTransition
          && run.pageTransition.term===run.terms[run.index]) {
        const page=await chrome.tabs.sendMessage(tab.id,{action:'ok-public-form',command:'inspect',
          firstSearch:true,term:run.terms[run.index]},{frameId:0}).catch(()=>null);
        if(page?.phase==='rows' && page.pagination?.schema===1
            && page.pagination.index===run.pageTransition.to)return page;
        if(page?.phase==='rows' && !page.paged && run.pageTransition.from>1
            && run.pageTransition.to===1)return page;
        if(page?.phase==='empty' && run.pageTransition.from>1
            && run.pageTransition.to===1)return page;
      }
      if (tab.url !== search || run.submitted || run.selected ||
          Date.now() < formOpenedAt(run) + 15000) return null;
      // A committed document can still be loading resources. Only classify the
      // stalled form here. The usual readiness check decides when to submit.
      const page = await chrome.tabs.sendMessage(tab.id, {action:'ok-public-form', command:'inspect'}, {frameId:0}).catch(()=>null);
      return page?.phase === 'ordinary-form-loading' || page?.phase === 'verification' ? page : null;
    }
    if(tab.url===search)return chrome.tabs.sendMessage(tab.id,{action:'ok-public-form',command:'inspect',firstSearch:run.submitted===true,term:run.submitted?run.terms[run.index]:undefined},{frameId:0}).catch(()=>null);
    if(run.selected && tab.url===detail+run.selected) {
      const read=await chrome.tabs.sendMessage(tab.id,{action:'ok-read-verified-detail'},{frameId:0}).catch(()=>null);
      if(read?.result)return {phase:'detail',record:read.result};
      if(read?.verification)return {phase:'verification'};
    } else if(tab.url && tab.url!=='about:blank')throw Error('The Oklahoma tab left the selected search.');
    return null;
  }
  function acceptedFinalReadDeadline(run, deadline) {
    const t=run.termTiming,now=Date.now();
    if(run.stopped||run.selected||run.submitted!==true||run.terms.length!==3||run.index!==2
        ||run.receipts.length!==2||!run.receipts.every((r,i)=>r.term===run.terms[i]
          &&['rows','empty'].includes(r.phase)&&Array.isArray(r.rows))
        ||!t||![1,2].includes(t.clicks)||t.lastPhase==='verification'
        ||!Number.isFinite(run.navigationStarted)||run.navigationStarted>now)return deadline;
    const dispatched=t.clicks===2?t.retried:t.clicked;
    if(!Number.isFinite(dispatched)||dispatched<run.navigationStarted||dispatched>now
        ||dispatched>run.navigationStarted+33000||!Number.isFinite(t.postNavigation)
        ||t.postNavigation<dispatched||t.postNavigation>now)return deadline;
    // Finish observing the already accepted final POST. Neither this window
    // nor the original lookup clock is renewed by another poll or notice.
    return Math.max(deadline,Math.min(run.navigationStarted+38000,dispatched+5000));
  }
  function sourcePauseDeadline(run,page,deadline){
    const t=run.termTiming;
    if(!run.sourceWaitUntil&&run.allowSourceWait&&!run.stopped&&!run.selected&&run.submitted
        &&run.index>0&&run.receipts.length===run.index
        &&run.receipts.every((r,i)=>r.term===run.terms[i]&&['rows','empty'].includes(r.phase)&&Array.isArray(r.rows))
        &&page?.phase==='verification'&&page.rejected&&t?.clicks===1
        &&Number.isFinite(t.cancelled)&&Number.isFinite(t.refused)
        &&t.cancelled>=t.clicked&&t.refused>=t.clicked&&!Number.isFinite(t.postNavigation)){
      // One fixed original lookup clock; polling and later notices never renew it.
      run.sourceWaitUntil=run.navigationStarted+60000;
      t.sourcePauseReadUntil=run.sourceWaitUntil;
    }
    return Math.max(deadline,run.sourceWaitUntil||0);
  }
  async function wait(run, phases, deadline, quickRejection=false, verificationDeadline=deadline, acceptedFinalResponse=false) {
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
      if (phases.includes('form-stall') && Date.now() >= formOpenedAt(run) + 15000
          && (page?.phase === 'ordinary-form-loading' || page?.phase === 'initial-navigation-pending'))
        return {phase:'form-stall'};
      if(readingResults && page && run.termTiming){
        const timing=run.termTiming,dom=page.firstDom||{};
        for(const field of ['attached','notice','cleared','visible','refused','cancelled','postNavigation','retried','clickEvent','retryClickEvent','reloaded']){
          const t=dom[field];
          if(Number.isFinite(t) && t>=timing.clicked && t<=Date.now())timing[field] ??= t;
        }
        if(page.phase==='verification')timing.notice ??= Date.now();
        if(timing.notice && page.phase!=='verification')timing.cleared ??= Date.now();
        if(page.phase==='rows'||page.phase==='empty')timing.read ??= Date.now();
        timing.last=Date.now();
        timing.lastPhase=page.phase;
      }
      if(acceptedFinalResponse && readingResults){
        const finalRead=acceptedFinalReadDeadline(run,deadline);
        if(finalRead>deadline){deadline=finalRead;run.termTiming.finalResponseReadUntil=finalRead;}
      }
      if(readingResults)deadline=sourcePauseDeadline(run,page,deadline);
      if(quickRejection && readingResults && page?.phase==='name' && page.retryReady && !run.retried)return {...page,phase:'retry-ready'};
      if(page?.phase==='changed-name')throw Error('The Oklahoma name field changed after submission. The original search could not be verified.');
      if(page?.phase==='verification') {
        // A wait notice may clear in this same tab. Only an explicitly
        // declined submission takes the existing single-retry branch.
        if(quickRejection && page.rejected)return page;
        deadline=Math.max(deadline,verificationDeadline);
      } else {
        if(page?.phase==='empty-paged' && phases.includes('rows'))return page;
        if(page && (phases.includes(page.phase) || page.phase==='incomplete'))return page;
      }
      if(readingResults && !atLimit)finalRead=true;
      if(Date.now()<deadline)await new Promise(resolve=>setTimeout(resolve,Math.min(200,deadline-Date.now())));
    }
    if(!run.stopped && last?.phase==='verification')return last;
    if(!run.stopped && readingResults && last?.phase==='name')return {phase:'form-no-result'};
    if(run.stopped)throw Error('Oklahoma check stopped.');
    if(phases.includes('detail'))return {phase:'detail-timeout'};
    const stage=phases.includes('choose')?'search form':phases.includes('rows')?'search results':'name form';
    throw Error('Oklahoma did not finish loading the '+stage+' within the lookup deadline.');
  }
  function formOpenedAt(run) {
    return run.index === 0 ? run.navigationStarted : run.termTiming.opened;
  }
  async function readForm(run, phases, deadline, opening) {
    const canRefresh = opening && !Number.isFinite(run.termTiming.formRefresh);
    const stalled = canRefresh ? ['form-stall'] : [];
    // Preserve the existing initial gateway recovery. Later terms must show a
    // recognizable ordinary form before we can reopen their search page.
    const gateway = canRefresh && run.index === 0 ? ['gateway-error'] : [];
    let page = await wait(run, [...phases, ...stalled, ...gateway], deadline);
    if (page.phase === 'choose') {
      await act(run, 'choose');
      page = await wait(run, ['name', ...stalled], deadline);
    }
    if (canRefresh && ['form-stall', 'gateway-error'].includes(page.phase)
        && !run.stopped && !run.submitted && Date.now() < deadline) {
      run.termTiming.formRefresh = Date.now();
      if (page.phase === 'gateway-error') await chrome.tabs.reload(run.tabId);
      else await chrome.tabs.update(run.tabId, {url:search});
      return readForm(run, ['choose','name'], deadline, false);
    }
    return page;
  }
  async function act(run,command,term) {
    const result=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command,term,firstSearch:command==='submit'},{frameId:0});
    if(command==='submit' && ['verification','waiting','ordinary-form-loading'].includes(result?.phase))return false;
    if(result?.phase!=='dispatched')throw Error('Oklahoma did not accept the '+command+' action.');
    if(command==='submit'){
      Object.assign(run.termTiming,{clicked:result.clicked||Date.now(),clicks:1,...(result.clickEvent?{clickEvent:result.clickEvent}:{}),...(result.postNavigation?{postNavigation:result.postNavigation}:{})});
    }
    return true;
  }
  async function returnToSearch(run,deadline){
    while(!run.stopped && Date.now()<deadline){
      const reset=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command:'reset-search'},{frameId:0}).catch(()=>null);
      if(reset?.phase==='dispatched'){run.resetDispatched=true;return;}
      if(['choose','name','verification'].includes(reset?.phase))return;
      if(reset?.phase==='incomplete')throw Error('Oklahoma did not expose its native search reset.');
      await new Promise(resolve=>setTimeout(resolve,Math.min(100,Math.max(0,deadline-Date.now()))));
    }
    if(run.stopped)throw Error('Oklahoma check stopped.');
    throw Error('Oklahoma did not finish returning to its search form within the lookup deadline.');
  }
  async function perform(run,resume) {
    const started=Date.now();
    const deadline=(resume ? started : run.navigationStarted) + 25000;
    const completed=run.receipts.map(r=>({term:r.term,count:r.rows.length}));
    function unavailable(at) {
      const progress={
        completed,term:run.terms[run.index],submitted:run.submitted===true,
        declined:at==='search results' && run.termTiming?.clicks===1 &&
          Number.isFinite(run.termTiming.cancelled) && Number.isFinite(run.termTiming.refused) &&
          !Number.isFinite(run.termTiming.postNavigation),
        filing:run.selected||null,elapsedMs:Date.now()-started
      };
      // WF already carries a selected filing link through its deadline result.
      if(at==='filing detail' && run.selected)
        return {phase:'connector-deadline',stage:'reading',filing:run.selected,verification:true,at,progress};
      const result={phase:'source-unavailable',at,progress};
      if(progress.declined)
        result.error='Oklahoma declined Search for “'+progress.term+'”. Verification remained on screen through the lookup deadline. Registration remains unconfirmed.';
      return result;
    }
    for(;run.index<run.terms.length;run.index++) {
      const term=run.terms[run.index];
      run.termTiming=run.timings[run.index] ||= {opened:Date.now(),clicks:0};
      const finalTerm = run.terms.length === 3 && run.index === 2 && run.receipts.length === 2;
      // Share the existing final result window with dispatch after two complete pages.
      // Anchor both to the lookup clock, including time already spent on earlier terms.
      const hasCompletedPage = run.receipts.length > 0;
      const formDeadline = run.sourceWaitUntil || (hasCompletedPage ? deadline + 8000 : deadline);
      let responseDeadline=formDeadline;
      if(!run.selected){
        if (finalTerm && Date.now() >= formDeadline)
          throw Error('Oklahoma did not finish loading the search form within the lookup deadline.');
        // Updating the current POST URL can reload its previous result grid.
        // Use the registry's own Cancel control to return to Available Searches.
        if(!resume && run.index)await returnToSearch(run,formDeadline);
        const opening = !resume && !run.submitted;
        let page = await readForm(run, resume ? ['choose','name','rows','empty'] : ['choose','name'], formDeadline, opening);
        delete run.resetDispatched;
        if (page.phase === 'verification') return unavailable('search form');
        if (opening && Date.now() >= formDeadline)
          throw Error('Oklahoma did not finish loading the search form within the lookup deadline.');
        let submittedHere=false;
        if(page.phase==='name'){
          if(run.submitted && !run.rejected)throw Error('The original Oklahoma submission is unconfirmed.');
          if(run.retried && run.submitted)throw Error('Oklahoma did not accept the retried search.');
          if(run.submitted)run.retried=true;
          run.termTiming.ready=Date.now();
          while(!(await act(run,'submit',term))){
            // No click was dispatched. Keep the original clock and the same form.
            await new Promise(resolve=>setTimeout(resolve,Math.max(0,Math.min(200,formDeadline-Date.now()))));
            page=await readForm(run,['name'],formDeadline,opening);
            if(page.phase==='verification')return unavailable('name form');
            if(page.phase!=='name' || run.stopped || Date.now()>=formDeadline)
              throw Error('Oklahoma did not finish loading the name form within the lookup deadline.');
          }
          submittedHere=true;run.submitted=true;run.rejected=false;
          if(finalTerm && !run.sourceWaitUntil){
            responseDeadline=Math.min(formDeadline,Math.max(deadline,Date.now()+11000));
          }
          page=await wait(run,['rows','empty'],responseDeadline,true,responseDeadline,finalTerm);
        }
        const briefRefusal=page.phase==='retry-ready';
        if((briefRefusal || page.phase==='verification' && page.rejected) && !run.retried && submittedHere && Date.now()<responseDeadline) {
          run.rejected=true;
          // Wait for the state's ordinary form or its results. The wait notice
          // can outlast ten seconds, and the state may deliver rows on its own.
          // Share the already supported 33-second search ceiling across terms.
          // Only observe during verification. The retry below needs a confirmed
          // refusal and the ordinary form, so an accepted search is never repeated.
          responseDeadline=Math.max(responseDeadline,run.sourceWaitUntil||deadline+8000);
          page=briefRefusal?{phase:'name'}:await wait(run,['name','rows','empty'],responseDeadline);
          responseDeadline=Math.max(responseDeadline,run.sourceWaitUntil||0);
          if(page.phase==='name'){
            if(Date.now()>=responseDeadline)throw Error('The Oklahoma name form returned after the lookup deadline.');
            const retry=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command:'retry-rejected',term,firstSearch:true,requireRefusal:true},{frameId:0});
            if(retry?.phase==='dispatched'){
              run.retried=true;
              if(run.termTiming){
                run.termTiming.clicks=2;run.termTiming.retried=retry.clicked||Date.now();
                if(retry.clickEvent)run.termTiming.retryClickEvent=retry.clickEvent;
                if(retry.postNavigation)run.termTiming.postNavigation=retry.postNavigation;
              }
              // The state cleared its notice and accepted the ordinary form again.
              // Allow time to read the grid after the final query was actually dispatched.
              // Dispatch keeps the 33-second ceiling. A proved final POST can
              // finish its bounded read below without sending another search.
              const latestResultRead = run.sourceWaitUntil || deadline + 8000;
              responseDeadline = Math.min(latestResultRead, Math.max(responseDeadline, Date.now() + 5000));
              page=await wait(run,['rows','empty'],responseDeadline,false,responseDeadline,finalTerm);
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
        if(finalTerm && Number.isFinite(run.termTiming.finalResponseReadUntil))
          responseDeadline=Math.max(responseDeadline,run.termTiming.finalResponseReadUntil);
        if(page.phase==='verification')return unavailable('search results');
        if(page.phase==='form-no-result')return {phase:'form-no-result',term,clicks:run.termTiming?.clicks||1};
        if(!['rows','empty','empty-paged'].includes(page.phase))throw Error('Oklahoma returned an unreadable result grid.');
        const initialPage=page.pagination?.index;
        if(Number.isInteger(initialPage)&&initialPage>1&&Date.now()<responseDeadline){
          run.pageTransition={term,from:initialPage,to:1};
          const first=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command:'first-page',page:initialPage,next:1},{frameId:0}).catch(()=>null);
          if(first?.phase==='dispatched'&&first.from===initialPage&&first.to===1){
            while(Date.now()<responseDeadline&&!run.stopped){
              const observed=await observe(run);
              if(observed?.phase==='verification')break;
              if(observed?.phase==='empty'){page=observed;break;}
              if(observed?.phase==='rows'&&(!observed.paged||observed.pagination?.index===1)){page=observed;break;}
              await new Promise(resolve=>setTimeout(resolve,100));
            }
          }
          delete run.pageTransition;
        }
        if(page.phase==='empty-paged')throw Error('Oklahoma did not finish returning the new search’s first page. Registration remains unconfirmed.');
        const pages=[];
        let rows=page.rows||[],hadPages=!!page.paged;
        while(page.phase==='rows'&&page.pagination){
          const p=page.pagination;
          if(p.schema!==1||p.index!==pages.length+1||pages.length>=40)break;
          pages.push({index:p.index,url:search,observed_at:Date.now()/1000,rows:page.rows,
            has_next:p.has_next,next_page:p.next_page});
          if(!p.has_next||pages.length>=40||rows.some(row=>filingNameKey(row.name)===filingNameKey(run.name)))break;
          if(Date.now()>=responseDeadline||run.stopped)break;
          run.pageTransition={term,from:p.index,to:p.next_page};
          const next=await chrome.tabs.sendMessage(run.tabId,{action:'ok-public-form',command:'next-page',page:p.index,next:p.next_page},{frameId:0}).catch(()=>null);
          if(next?.phase!=='dispatched'||next.from!==p.index||next.to!==p.next_page)break;
          let advanced=null;
          while(Date.now()<responseDeadline&&!run.stopped){
            const observed=await observe(run);
            if(observed?.phase==='verification')break;
            if(observed?.phase==='rows'&&observed.pagination?.index===p.index+1){advanced=observed;break;}
            if(observed?.phase==='rows'&&observed.pagination?.index!==p.index)break;
            await new Promise(resolve=>setTimeout(resolve,100));
          }
          delete run.pageTransition;
          if(!advanced)break;
          page=advanced;rows=[...rows,...page.rows];
        }
        const matches=rows.filter(row=>filingNameKey(row.name)===filingNameKey(run.name));
        delete run.pageTransition;
        run.receipts.push({term,phase:page.phase,paged:hadPages,rows,assisted:resume && !submittedHere,
          ...(Number.isInteger(initialPage)&&initialPage>1?{initial_page:initialPage}:{}),
          ...(pages.length?{pagination_schema:1,pages}:{})});
        completed.push({term,count:rows.length,elapsedMs:Date.now()-started});
        resume=false;run.submitted=false;run.rejected=false;run.retried=false;
        if(!matches.length)continue;
        const activeNames = matches.filter(row => row.legalNameStatus === 'legal in use');
        const selected = matches.length === 1 ? matches[0] :
          activeNames.length === 1 && matches.every(row => row === activeNames[0] || row.legalNameStatus === 'legal former')
            ? activeNames[0] : null;
        if (!selected) return {phase:'competing-filings',receipts:run.receipts};
        run.selected=selected.id;
        run.selectedName=selected.name;
        run.selectedLegalNameStatus=selected.legalNameStatus;
        // Notify the owner before navigation, which can itself stall.
        chrome.tabs.sendMessage(run.owner,{action:'ok-filing-opened',id:run.id,filing:run.selected,receipts:run.receipts,name:run.selectedName},{frameId:0}).catch(()=>{});
        await chrome.tabs.update(run.tabId,{url:detail+run.selected});
      }
      const openedAt=Date.now();
      function reportStage(stage){
        chrome.tabs.sendMessage(run.owner,{action:'ok-detail-stage',id:run.id,filing:run.selected,stage},{frameId:0}).catch(()=>{});
      }
      reportStage('reading');
      const legacyResponse=run.sourceWaitUntil?Math.min(responseDeadline,deadline+8000):responseDeadline;
      const legacyDetail=Math.min(legacyResponse+3000,Math.max(legacyResponse,openedAt+12000));
      const detailDeadline=run.sourceWaitUntil?Math.min(run.navigationStarted+90000,Math.max(legacyDetail,openedAt+12000)):legacyDetail;
      // The official detail can release its filing history without any user action.
      // Start the allowance once per selected filing, never once per observation.
      const legacyVerification=Math.min(deadline+27000,openedAt+22000);
      const verificationDeadline=run.sourceWaitUntil?Math.min(run.navigationStarted+90000,Math.max(legacyVerification,openedAt+22000)):legacyVerification;
      const page=await wait(run,['detail'],detailDeadline,false,verificationDeadline);
      if(page.phase==='verification')return unavailable('filing detail');
      if(page.phase==='detail-timeout')return {phase:'connector-deadline',stage:'reading',filing:run.selected};
      if(!page.record || page.record.identifier!==run.selected ||
          (normalize(page.record.name)!==normalize(run.selectedName||run.name) && !verifiedFormerName(run,page.record)))
        throw Error('The Oklahoma detail differs from the selected result.');
      if(run.stopped)throw Error('Oklahoma check stopped.');
      reportStage('capture');
      const originals = readSourceOriginals(run, page.record).catch(() => []);
      const captured=await captureOklahomaDetail(run.tabId,page.record,true);
      const documents = await originals;
      if (documents.length) captured.result.source_originals = documents;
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
    if(m?.action==='ok-source-wait-capability'){
      try{if(sender.id===chrome.runtime.id&&sender.frameId===0&&sender.tab&&new URL(sender.url).origin===origin)
        reply({ok:true,capability:'bounded-source-wait-v1'});}catch{/* Capability metadata only. */}
      return;
    }
    if(m?.action==='ok-first-navigation'){
      if(sender.id!==chrome.runtime.id||sender.frameId!==0||sender.url!==search||!sender.tab)return;
      const run=[...busy.values()].find(r=>r.tabId===sender.tab.id&&!r.stopped&&!r.selected
        &&r.submitted&&r.terms[r.index]===m.term),t=run?.termTiming,now=Date.now();
      if(t&&Number.isFinite(m.dispatched)&&Number.isFinite(m.at)&&Number.isFinite(t.ready)
          &&m.dispatched>=Math.max(t.ready,t.retried||t.clicked||0)&&m.dispatched<=m.at
          &&m.at<=now&&now-m.at<=5000){t.postNavigation=m.at;reply(true);}
      return;
    }
    if(m?.action==='ok-final-response-capability'){
      try{if(sender.id===chrome.runtime.id&&sender.frameId===0&&sender.tab&&new URL(sender.url).origin===origin)
        reply({ok:true,capability:'accepted-final-response-v1'});}catch{/* No source operation is authorized by a capability query. */}
      return;
    }
    if(m?.action==='ok-first-observer-ready'){
      if(sender.id===chrome.runtime.id && sender.frameId===0 && sender.url===search)
        reply([...busy.values()].some(run=>run.tabId===sender.tab?.id && run.submitted && !run.selected && !run.stopped));
      return;
    }
    if(m?.action!=='ok-first-pass'||sender.id!==chrome.runtime.id||!sender.tab||sender.frameId!==0||new URL(sender.url).origin!==origin)return;
    const claiming=['start','resume','selected-detail'].includes(m.command);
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
      else if(m.command==='selected-detail' && !run && typeof m.name==='string' && m.name.trim() && m.name.length<=500 &&
        typeof m.filing==='string' && /^[0-9]{1,20}$/.test(m.filing)){
        const now=Date.now();
        run={id:m.id,owner:sender.tab.id,name:m.name,terms:[m.name],selected:m.filing,selectedName:m.name,
          selectedLegalNameStatus:m.legalNameStatus==='legal former'?'legal former':undefined,
          index:0,receipts:[],navigationStarted:now,expires:now+600000};
        const tab=await chrome.tabs.create({url:detail+m.filing,windowId:sender.tab.windowId,active:false});
        run.tabId=tab.id;
      }else if(m.command==='start' && !run && typeof m.name==='string' && m.name.trim() && m.name.length<=300 &&
        Array.isArray(m.terms) && m.terms.length && m.terms.length<=40 && m.terms.every(s=>typeof s==='string' && s.trim() && s.length<=300)){
        run={id:m.id,owner:sender.tab.id,name:m.name,terms:m.terms,selected:'',index:0,receipts:[],expires:Date.now()+600000,
          allowSourceWait:m.sourceWait==='bounded-source-wait-v1'&&m.terms.length===3};
        run.navigationStarted = Date.now();
        const tab=await chrome.tabs.create({url:search,windowId:sender.tab.windowId,active:false});
        run.tabId=tab.id;
      }else throw Error('Invalid Oklahoma search or expired verification.');
      if (/^[a-f0-9-]{36}$/.test(m.sourceRun || '') && /^\d{2}-?\d{7}$/.test(m.ein || '') &&
          Array.isArray(m.sourceKeys) && m.sourceKeys.length) {
        run.sourceRun = m.sourceRun;
        run.ein = m.ein.replace('-', '');
        run.sourceKeys = m.sourceKeys;
      }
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


// The worker signs only its own source reads. Enroll its public key through
// the staging configuration. The private key is nonexportable and local.
let okKeyPromise;
function okSourceKeyPair() {
  if (okKeyPromise) return okKeyPromise;
  okKeyPromise = (async () => {
    const db = await new Promise((resolve, reject) => {
      const open = indexedDB.open('ok-source-witness', 1);
      open.onupgradeneeded = () => open.result.createObjectStore('keys');
      open.onsuccess = () => resolve(open.result);
      open.onerror = () => reject(open.error);
    });
    try {
      const existing = await new Promise((resolve, reject) => {
        const req = db.transaction('keys').objectStore('keys').get('p256');
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
      if (existing) return existing;
      const keys = await crypto.subtle.generateKey({name:'ECDSA', namedCurve:'P-256'}, false, ['sign','verify']);
      await new Promise((resolve, reject) => {
        const tx = db.transaction('keys','readwrite');
        tx.objectStore('keys').add(keys,'p256');
        tx.oncomplete = resolve;
        tx.onabort = () => reject(tx.error);
      });
      return keys;
    } finally { db.close(); }
  })().catch(error => { okKeyPromise = undefined; throw error; });
  return okKeyPromise;
}

async function okSourceEnrollmentKey() {
  const {publicKey} = await okSourceKeyPair();
  const point = await crypto.subtle.exportKey('raw', publicKey);
  return btoa(String.fromCharCode(...new Uint8Array(point)));
}

// The extension's own setup page exposes only its public verification key.
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.action !== 'ok-show-enrollment-key' || sender.id !== chrome.runtime.id ||
      sender.url !== chrome.runtime.getURL('ok-source-setup.html')) return;
  okSourceEnrollmentKey().then(key => reply({key}), () => reply({error:'Key unavailable'}));
  return true;
});
