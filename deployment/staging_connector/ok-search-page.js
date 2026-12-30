// Only operates the public charity search controls. Verification belongs to the state.
(() => {
  const searchUrl = 'https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
  if (location.href !== searchUrl || window !== top) return;
  const normalize = value => value.trim().replace(/\s+/g, ' ');
  function nameForm() {
    const field = document.querySelector('input[name*="singlename" i]');
    const button = document.querySelector('input[id$="_SearchNameButton" i],button[id$="_SearchNameButton" i]');
    if ([field, button].every(el => el && !el.matches(':disabled') && !el.closest('[aria-disabled="true"],[aria-busy="true"],[inert]') && el.getClientRects().length) && !field.readOnly)
      return {field, button};
    return null;
  }
  function inspect() {
    const main = document.querySelector('main') || document.body;
    const text = main.innerText;
    if (/please wait for security verification|complete the verification|verify (?:that )?you are human|access denied|^(?:security verification|verification required)$/im.test(text))
      return {phase:'verification',rejected:/please wait for security verification to complete and try again/i.test(text)};
    const grid = main.querySelector('[id$="_EntityGridView"]');
    if (grid) {
      const rows = [];
      const headers = Array.from(grid.querySelectorAll('th'), cell => normalize(cell.innerText).toLowerCase());
      const entityIndex = headers.indexOf('entity type');
      const nameStatusIndex = headers.indexOf('name type & status');
      for (const row of grid.querySelectorAll('tr')) {
        const link = row.querySelector('a[href*="charityDetail.aspx"]');
        if (!link) continue;
        const id = link.innerText.trim();
        const href = new URL(link.href);
        const name = row.querySelector('[id$="_lblName"]')?.innerText || row.cells?.[1]?.innerText;
        if (!/^\d{1,20}$/.test(id) || href.href !== 'https://business.sos.ok.gov/corp/charityDetail.aspx?id='+id || !name?.trim())
          return {phase:'incomplete'};
        const record = {id, name:normalize(name)};
        if(entityIndex>=0&&nameStatusIndex===entityIndex+2){
          record.entityType=normalize(row.cells[entityIndex]?.innerText||'');
          record.relatedParty=normalize(row.cells[entityIndex+1]?.innerText||'');
        }
        if (row.cells?.[entityIndex]?.innerText.trim() === 'Charitable Organization') {
          const designation = normalize(row.cells[nameStatusIndex]?.innerText || '').toLowerCase();
          if (['legal in use', 'legal former'].includes(designation)) record.legalNameStatus = designation;
        }
        rows.push(record);
      }
      const paged = !!main.querySelector('a[href*="Page$"]');
      if (rows.length) {
        let pagination;
        if(paged){
          const pagers=[...main.querySelectorAll('.AspNet-GridView-Pagination')];
          const pager=pagers.length===1?pagers[0]:null;
          const current=pager?[...pager.querySelectorAll('span')].filter(e=>/^\d+$/.test(e.innerText.trim())):[];
          const links=pager?[...pager.querySelectorAll('a')]:[];
          const pattern=/^javascript:__doPostBack\('([^']+\$EntityGridView)','Page\$(\d+|First|Last)'\)$/;
          const parsed=links.map(e=>pattern.exec(e.getAttribute('href')||''));
          // Unknown pager markup still supplies readable first-page rows for
          // the existing independently verified positive path. It cannot
          // supply a completed-page proof or authorize a negative.
          if(!pager||current.length!==1||parsed.some(v=>!v)||parsed.some(v=>v[1].replace(/\$/g,'_')!==grid.id))return {phase:'rows',rows,paged};
          const index=Number(current[0].innerText.trim());
          const next=links.find((e,i)=>parsed[i][2]===String(index+1));
          const more=parsed.some(v=>v[2]==='Last'||/^\d+$/.test(v[2])&&Number(v[2])>index);
          if(!Number.isSafeInteger(index)||index<1||more&&!next)return {phase:'rows',rows,paged};
          const first=index===1||parsed.some(v=>['1','First'].includes(v[2]));
          if(!first)return {phase:'rows',rows,paged};
          pagination={schema:1,index,has_next:more,next_page:next?index+1:null};
        }
        return {phase:'rows',rows,paged,...(pagination?{pagination}:{})};
      }
      const empty = grid.querySelector('tfoot tr.AspNet-GridView-Empty [id$="_NoResultsLabel"]');
      if (empty?.getClientRects().length && !grid.querySelector('tbody tr td') &&
          normalize(empty.innerText).toLowerCase() === 'no results found for criteria.') {
        if (!paged) return {phase:'empty'};
        // Cancel preserves the previous query's page index. A new query can
        // therefore show an empty page34 with its old pager still present.
        // This is not a completed negative: expose only a validated rewind.
        const pagers=[...main.querySelectorAll('.AspNet-GridView-Pagination')];
        const pager=pagers.length===1?pagers[0]:null;
        const current=pager?[...pager.querySelectorAll('span')].filter(e=>/^\d+$/.test(e.innerText.trim())):[];
        const pattern=/^javascript:__doPostBack\('([^']+\$EntityGridView)','Page\$(\d+|First|Last)'\)$/;
        const links=pager?[...pager.querySelectorAll('a')]:[];
        const parsed=links.map(e=>pattern.exec(e.getAttribute('href')||''));
        const index=current.length===1?Number(current[0].innerText.trim()):NaN;
        if (Number.isSafeInteger(index) && index>1 && index<=40 && parsed.length &&
            parsed.every(v=>v && v[1].replace(/\$/g,'_')===grid.id) &&
            parsed.some(v=>['1','First'].includes(v[2])))
          return {phase:'empty-paged',pagination:{schema:1,index},paged:true,rows:[]};
      }
    }
    if (!grid && /^(?:no records found|no matching records(?: found)?|no results found)(?: with your search criteria)?[.!]?$/im.test(text))
      return {phase:'empty'};
    if (nameForm()) return {phase:'name'};
    const choose = main.querySelector('input[id$="_buttonOk" i]');
    if (choose && !choose.matches(':disabled') && choose.getClientRects().length && /search by name/i.test(text))
      return {phase:'choose'};
    if (/^(?:502\s+bad gateway|503\s+service (?:temporarily )?unavailable|504\s+gateway (?:timeout|time-out))$/im.test(text.trim()))
      return {phase:'gateway-error'};
    // Only a recognizable ordinary form can authorize a slow-load refresh.
    const field = main.querySelector('input[name*="singlename" i],input[id$="_RadioButtonList1_0" i]');
    if (field && /enter entity name|available searches|search by name|entity name/i.test(text)) {
      const verificationVisible = /security verification|verification required|verify (?:that )?you|checking your browser/i.test(text)
        || Array.from(main.querySelectorAll('iframe,input[type="checkbox"],[role="checkbox"]'))
          .some(el => el.getClientRects().length);
      if (!verificationVisible) return {phase:'ordinary-form-loading'};
    }
    return {phase:'waiting'};
  }
  // Observe only a connector-owned first search. Times describe DOM observations,
  // not network responses. A new document can already contain results at attachment.
  let firstProbe;
  function observeFirstSearch(reset=false) {
    if (reset && firstProbe) firstProbe.close();
    if (firstProbe && !reset) return firstProbe.times;
    const times={attached:Date.now()};
    // Record a top-level reload. The worker discards reloads preceding this search.
    if (globalThis.performance?.getEntriesByType?.('navigation')?.[0]?.type === 'reload')
      times.reloaded = Math.round(performance.timeOrigin);
    let sawNotice=false;
    function sample() {
      const state=inspect(),phase=state.phase;
      const now=Date.now();
      if(phase==='verification') {times.notice ??= now;if(state.rejected)times.refused=now;sawNotice=true;}
      else if(sawNotice){times.cleared ??= now;sawNotice=false;}
      const grid=(document.querySelector('main')||document.body).querySelector('[id$="_EntityGridView"]');
      if((phase==='rows' && grid?.getClientRects().length) || phase==='empty') {times.visible ??= now;close();}
    }
    const observer=new MutationObserver(sample);
    const timeout=setTimeout(close,35000);
    function onNavigate(event){
      if(event.formData && event.destination.url===searchUrl){
        times.postNavigation ??= Date.now();
        // The old document can disappear before the worker's next inspection.
        // Send only this connector-dispatched native navigation observation.
        if(firstProbe?.term && Number.isFinite(firstProbe.dispatched))
          chrome.runtime.sendMessage({action:'ok-first-navigation',term:firstProbe.term,
            dispatched:firstProbe.dispatched,at:times.postNavigation}).catch(()=>{});
      }
    }
    window.navigation?.addEventListener('navigate',onNavigate);
    function close(){observer.disconnect();clearTimeout(timeout);window.navigation?.removeEventListener('navigate',onNavigate);}
    firstProbe={times,close};
    observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class','style','hidden']});
    sample();
    return times;
  }
  function retryReady(term){
    const p=firstProbe,t=p?.times,form=nameForm();
    return !!(p && form && p.button===form.button && p.term===term &&
      (!form.field.value.trim() || form.field.value===term) && t.cancelled && t.refused && t.cleared>=t.refused &&
      !t.postNavigation && !t.retried && window.navigation);
  }
  // Capture the page's decision on the native form action. A click and an
  // accepted navigation are distinct, and neither proves receipt by the registry.
  function dispatchSearch(button,term,first,retry){
    const at=Date.now();
    if(!first){button.click();return {phase:'dispatched',clicked:at};}
    const times=observeFirstSearch(!retry);
    firstProbe.button=button;firstProbe.term=term;firstProbe.dispatched=at;
    if(retry)times.retried=at;
    let click,submission;
    const onClick=e=>{if(e.target===button){click=e;times[retry?'retryClickEvent':'clickEvent']=Date.now();}};
    const onSubmit=e=>{if(e.target===button.form)submission=e;};
    window.addEventListener('click',onClick,true);
    window.addEventListener('submit',onSubmit,true);
    try{button.click();}finally{
      window.removeEventListener('click',onClick,true);
      window.removeEventListener('submit',onSubmit,true);
    }
    if(click?.defaultPrevented || submission?.defaultPrevented)times.cancelled ??= at;
    return {phase:'dispatched',clicked:at,clickEvent:times[retry?'retryClickEvent':'clickEvent'],postNavigation:times.postNavigation};
  }
  // A form POST may replace the document. Start observing the replacement
  // at content-script attachment, before the worker's next read.
  chrome.runtime.sendMessage({action:'ok-first-observer-ready'}).then(active=>{
    if(active===true)observeFirstSearch();
  }).catch(()=>{});
  chrome.runtime.onMessage.addListener((m,sender,reply)=>{
    if (sender.id!==chrome.runtime.id || sender.tab || m?.action!=='ok-public-form') return;
    const state=inspect();
    if(m.command==='reset-search'){
      if(['choose','name','verification'].includes(state.phase)){reply(state);return;}
      const cancel=document.querySelector('input[id$="_Button9" i],button[id$="_Button9" i]');
      if(['rows','empty'].includes(state.phase) && cancel && !cancel.matches(':disabled')
          && cancel.getClientRects().length && /^cancel$/i.test(normalize(cancel.value||cancel.innerText))){
        reply({phase:'dispatched'});cancel.click();return;
      }
      reply({phase:'incomplete'});return;
    }
    if(m.command==='first-page'&&['rows','empty-paged'].includes(state.phase)&&state.pagination?.index>1
       &&m.page===state.pagination.index&&m.next===1){
      const link=[...document.querySelectorAll('.AspNet-GridView-Pagination a')].find(e=>
        /'Page\$(?:1|First)'\)$/.test(e.getAttribute('href')||''));
      if(link&&link.getClientRects().length){
        const native=new CustomEvent('cc-ok-native-pager',{cancelable:true,detail:{from:m.page,to:1}});
        const handled=!document.dispatchEvent(native);
        reply(handled?{phase:'dispatched',from:m.page,to:1}:{phase:'incomplete'});return;
      }
      reply({phase:'incomplete'});return;
    }
    if(m.command==='next-page'&&state.phase==='rows'&&state.pagination?.has_next
       &&m.page===state.pagination.index&&m.next===state.pagination.next_page){
      const link=[...document.querySelectorAll('.AspNet-GridView-Pagination a')].find(e=>
        e.getAttribute('href')?.endsWith("'Page$"+m.next+"')"));
      if(link&&link.getClientRects().length){
        const native=new CustomEvent('cc-ok-native-pager',{cancelable:true,detail:{from:m.page,to:m.next}});
        const handled=!document.dispatchEvent(native);
        reply(handled?{phase:'dispatched',from:m.page,to:m.next}:{phase:'incomplete'});return;
      }
      reply({phase:'incomplete'});return;
    }
    // The worker sends this command only after observing the explicit rejection.
    if (m.command==='retry-rejected' && state.phase==='name') {
      if((m.requireRefusal && !retryReady(m.term)) || (m.firstSearch && (firstProbe?.times.postNavigation || firstProbe?.times.retried))){
        reply({phase:'waiting'});return;
      }
      const form=nameForm();
      if (!form || typeof m.term!=='string' || !m.term.trim() || m.term.length>300) {
        reply({phase:'waiting'}); return;
      }
      if (!form.field.value.trim()) {
        form.field.value=m.term;
        form.field.dispatchEvent(new Event('input',{bubbles:true}));
        form.field.dispatchEvent(new Event('change',{bubbles:true}));
      }
      const current=inspect();
      if (current.phase==='name' && nameForm()?.button===form.button && form.field.isConnected && form.field.value===m.term) {
        reply(dispatchSearch(form.button,m.term,m.firstSearch,true)); return;
      }
      reply(current); return;
    }
    if (m.command==='inspect') {
      const value=state.phase==='name' ? nameForm()?.field.value : '';
      if(typeof m.term==='string' && value?.trim() && value!==m.term){
        reply({phase:'changed-name'});return;
      }
      if(m.firstSearch){state.firstDom=observeFirstSearch();state.retryReady=state.phase==='name' && retryReady(m.term);}
      reply(state);return;
    }
    if (m.command==='choose' && state.phase==='choose') {
      const choose=document.querySelector('input[id$="_buttonOk" i]');
      const radio=document.querySelector('input[type="radio"][id$="_RadioButtonList1_0"]');
      if(radio && !radio.checked) radio.click();
      if(radio && !radio.checked) {reply({phase:'incomplete'});return;}
      reply({phase:'dispatched'}); choose.click(); return;
    }
    if (m.command==='submit' && state.phase==='name' && typeof m.term==='string' && m.term.trim() && m.term.length<=300) {
      const field=document.querySelector('input[name*="singlename" i]');
      const submit=document.querySelector('input[id$="_SearchNameButton" i],button[id$="_SearchNameButton" i]');
      if (!submit || submit.disabled) {reply({phase:'waiting'});return;}
      if(field.value!==m.term){
        field.value=m.term;
        field.dispatchEvent(new Event('input',{bubbles:true}));
        field.dispatchEvent(new Event('change',{bubbles:true}));
      }
      // The form can enter a busy state synchronously when its value changes.
      const prepared=inspect();
      if(prepared.phase!=='name'){reply(prepared);return;}
      if(!submit.isConnected || nameForm()?.button!==submit || nameForm()?.field!==field || field.value!==m.term){reply({phase:'waiting'});return;}
      reply(dispatchSearch(submit,m.term,m.firstSearch,false));return;
    }
    reply(state);
  });
})();
