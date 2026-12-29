/* Ordinary BOSS discovery in an owned tab. No credentials or identity decisions. */
const CCDCBossDiscovery=(()=>{
 'use strict';
 const SEARCH='https://boss.dc.gov/business/business-license-search';
 const SEARCHES=[SEARCH,'https://boss.dc.gov/homepage/business-license-search'];
 const DETAILS=['https://boss.dc.gov/licensing/license-details','https://boss.dc.gov/homepage/license-details'];
 const API='https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details';
 const BASE=['discovery_schema','ein','expires_at','issued_at','name','operation','run_id','state','url'];
 const text=s=>typeof s==='string'&&s.trim().length>0&&s.length<=300;
 const captureRails=new Map();
 const inspectedSnapshots=new Map();
 const snapshotOrigin=s=>JSON.stringify([s?.tab?.id,s?.tab?.windowId,s?.url,s?.documentId||'']);
 const snapshotKey=(d,s)=>snapshotOrigin(s)+':'+d.run_id+':'+d.identifier;
 function pruneSnapshots(){
  for(const [key,value] of inspectedSnapshots)if(value.until<=Date.now())inspectedSnapshots.delete(key);
  let bytes=[...inspectedSnapshots.values()].reduce((n,v)=>n+v.image.length,0);
  for(const [key,value] of inspectedSnapshots){if(inspectedSnapshots.size<=100&&bytes<=16000000)break;bytes-=value.image.length;inspectedSnapshots.delete(key);}
 }
 function takeInspectedSnapshot(d,sender){
  pruneSnapshots();
  if(typeof sender?.documentId!=='string'||!sender.documentId||d?.inspection_snapshot_schema!==1||d.deadline_schema!==1||!Number.isFinite(d.archive_expires_at)
     ||d.archive_expires_at<=d.expires_at||d.archive_expires_at>d.issued_at+120.1
     ||Date.now()/1000>=d.archive_expires_at)return null;
  const key=snapshotKey(d,sender),saved=inspectedSnapshots.get(key);
  if(!saved||saved.ein!==d.ein||saved.issued_at!==d.issued_at||saved.expires_at!==d.expires_at
     ||saved.captured_at>d.expires_at||saved.captured_at<d.issued_at
     ||JSON.stringify(CCDCSource.fields(saved.url,saved.public_text,d))!==JSON.stringify(saved.source_fields))return null;
  inspectedSnapshots.delete(key);
  const held=captureRails.get(railKey(d,sender));if(held)releaseCaptureRail(held).catch(()=>{});
  const {ein,issued_at,expires_at,until,...payload}=saved;
  return {ok:true,request:d,...payload,timing:{seconds:0,queue_seconds:0,active_seconds:0,inspection_snapshot_reused:true}};
 }
 const railKey=(d,sender)=>sender?.tab?.id+':'+d.run_id;
 async function releaseCaptureRail(held){
  if(captureRails.get(held.key)!==held)return;
  captureRails.delete(held.key);clearTimeout(held.timer);
  await CCSourceRail.release(held.rail);
 }
 function holdCaptureRail(d,sender,rail){
  if(!rail||!['discover','inspect'].includes(d.operation)||!valid(d)||!auroraBackgroundTrial(sender)
     ||!Number.isInteger(sender?.tab?.id)||!Number.isInteger(sender.tab.windowId)
     ||typeof sender.url!=='string'||captureRails.size>=2)return false;
  const duration=Math.min(2000,d.expires_at*1000-Date.now()-8000),key=railKey(d,sender);
  if(duration<=0||captureRails.has(key))return false;
  const held={key,rail,request:{...d,...(d.operation==='inspect'?{targets:d.targets.map(t=>({...t}))}:{terms:[...d.terms]})},origin:sender.tab.id,window:sender.tab.windowId,
   url:sender.url,document:sender.documentId||'',until:Date.now()+duration,timer:null};
  captureRails.set(key,held);
  held.timer=setTimeout(()=>{releaseCaptureRail(held).catch(()=>{});},duration);
  return true;
 }
 async function takeHandoffRail(d,sender,signal){
  const held=captureRails.get(railKey(d,sender));if(!held)return null;
  if(Date.now()>=held.until){await releaseCaptureRail(held);return null;}
  const norm=s=>String(s||'').toLowerCase().replace(/[^a-z0-9]/g,'');
  const continuation=held.request.operation==='discover'
   ? d.operation==='inspect'&&valid(d)&&d.name===held.request.name
   : d.operation==='detail'&&d.deadline_schema===1
     &&held.request.targets.some(t=>t.identifier===d.identifier&&norm(t.name)===norm(d.name));
  if(d.state!=='DC'||!continuation
     ||d.ein!==held.request.ein||d.run_id!==held.request.run_id
     ||d.issued_at!==held.request.issued_at||d.expires_at!==held.request.expires_at
     ||sender?.tab?.id!==held.origin||sender.tab.windowId!==held.window
     ||sender.url!==held.url||(sender.documentId||'')!==held.document)return null;
  if(signal?.aborted){await releaseCaptureRail(held);return null;}
  let timer;
  try{
   const origin=await Promise.race([chrome.tabs.get(held.origin),new Promise(resolve=>{
    timer=setTimeout(()=>resolve(null),Math.max(1,held.until-Date.now()));
   })]);
   if(captureRails.get(held.key)!==held)return null;
   if(signal?.aborted||Date.now()>=held.until||!origin||origin.url!==held.url||origin.windowId!==held.window){
    await releaseCaptureRail(held);return null;
   }
  }catch{await releaseCaptureRail(held);return null;}
  finally{clearTimeout(timer);}
  captureRails.delete(held.key);clearTimeout(held.timer);return held.rail;
 }
 const takeCaptureRail=(d,sender,signal)=>d.operation==='detail'?takeHandoffRail(d,sender,signal):Promise.resolve(null);
 const takeInspectionRail=(d,sender,signal)=>d.operation==='inspect'?takeHandoffRail(d,sender,signal):Promise.resolve(null);
 function valid(d){
  if(!d||d.state!=='DC'||d.discovery_schema!==1||d.url!==SEARCH||!/^\d{9}$/.test(d.ein)||d.ein==='000000000'
    ||!text(d.name)||!/^[a-f0-9]{32}$/.test(d.run_id)||![d.issued_at,d.expires_at].every(Number.isFinite)
    ||!(d.issued_at<=Date.now()/1000+5&&Date.now()/1000<d.expires_at&&d.expires_at>d.issued_at&&d.expires_at-d.issued_at<=90.1))return false;
  if(d.operation==='discover')return Object.keys(d).sort().join(',')===[...BASE,'terms'].sort().join(',')
    &&Array.isArray(d.terms)&&d.terms.length>0&&d.terms.length<=40&&d.terms.every(text)&&new Set(d.terms).size===d.terms.length;
  if(d.operation!=='inspect'||Object.keys(d).sort().join(',')!==[...BASE,'targets'].sort().join(',')||!Array.isArray(d.targets)
    ||!d.targets.length||d.targets.length>20)return false;
  return d.targets.every(r=>r&&Object.keys(r).sort().join(',')==='identifier,license_id,name'
    &&/^\d{4,16}$/.test(r.identifier)&&/^[a-fA-F0-9-]{36}$/.test(r.license_id)&&text(r.name))
    &&new Set(d.targets.map(r=>r.identifier)).size===d.targets.length;
 }
 function pageStep({phase,query,operation,target,expectedCount,pageOffset=0,exactName=false}){
  const visible=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden';
  const body=document.body?.innerText||'',url=location.href;
  if(url==='about:blank')return {waiting:true};
  if(phase==='grid-seed'||phase==='grid-count'||phase==='narrowing-count'){
   if(phase==='narrowing-count'){
    if(!['https://boss.dc.gov/business/business-license-search','https://boss.dc.gov/homepage/business-license-search'].includes(url))return {error:'unexpected_source_route'};
    if(/user validation required|verify you are human|recaptcha timeout|access denied/i.test(body))return {error:'source_verification_required'};
    const input=[...document.querySelectorAll('input')].filter(e=>visible(e)&&e.id.startsWith('searchValue_no_autofill_'));
    const radios=[...document.querySelectorAll('input[type="radio"]')].filter(e=>e.checked&&e.closest('mat-radio-button')?.innerText.trim()==='Contains');
    if(input.length!==1||input[0].value!==query||radios.length!==1
       ||document.getElementById('entityApplicantType')?.innerText.trim()!=='Business Name')return {error:'source_filter_changed'};
   }
   const counts={};
   for(const label of ['Business Results','Licensing Results']){
    const tabs=[...document.querySelectorAll('[role="tab"]')].filter(e=>visible(e)&&e.innerText.trim().startsWith(label));
    const match=tabs.length===1&&new RegExp(label+'\\s*\\((\\d+)\\)').exec(tabs[0].innerText);
    counts[label]=match?Number(match[1]):null;
   }
   if(phase!=='grid-seed'&&[...document.querySelectorAll('[role="progressbar"]')].some(visible))return {waiting:true};
   return {counts,url};
  }
  if(!['https://boss.dc.gov/business/business-license-search','https://boss.dc.gov/homepage/business-license-search',
       'https://boss.dc.gov/licensing/license-details','https://boss.dc.gov/homepage/license-details'].includes(url))return {error:'unexpected_source_route'};
  if(/user validation required|verify you are human|recaptcha timeout|access denied/i.test(body)
    ||[...document.querySelectorAll('iframe')].some(e=>visible(e)&&/recaptcha.*(?:anchor|bframe)/.test(e.src)))return {error:'source_verification_required'};
  if(phase==='detail'){
   if(!['https://boss.dc.gov/licensing/license-details','https://boss.dc.gov/homepage/license-details'].includes(url)
      ||document.readyState!=='complete'||[...document.querySelectorAll('[role="progressbar"]')].some(visible))return {waiting:true};
   const publicText=document.querySelector('main')?.innerText||'';
   if(!publicText.includes('License Information')||!(/Licensee Information|Registered\/Resident Agent Information/.test(publicText)))return {waiting:true};
   return {url,public_text:publicText};
  }
  if(phase==='return')return ['https://boss.dc.gov/business/business-license-search','https://boss.dc.gov/homepage/business-license-search'].includes(url)?{next:'type'}:{waiting:true};
  if(phase==='type'&&operation==='inspect'&&['https://boss.dc.gov/licensing/license-details','https://boss.dc.gov/homepage/license-details'].includes(url)){
   const back=[...document.querySelectorAll('button')].filter(e=>visible(e)&&!e.disabled&&e.innerText.trim()==='Back');
   if(back.length!==1)return {error:'source_return_navigation_unavailable'};
   back[0].click();return {next:'return'};
  }
  if(!['https://boss.dc.gov/business/business-license-search','https://boss.dc.gov/homepage/business-license-search'].includes(url))return {waiting:true};
  const one=(selector,test)=>{const found=[...document.querySelectorAll(selector)].filter(e=>visible(e)&&test(e));return found.length===1?found[0]:null;};
  const searchType=operation==='discover'?'Business Name':'License Number';
  const comparison=operation==='discover'&&!exactName?'Contains':'Exact Match';
  if(phase==='type'){
   const select=document.getElementById('entityApplicantType');if(!visible(select))return {waiting:true};
   if(select.innerText.trim()===searchType)return {next:'fill'};
   select.click();return {next:'option'};
  }
  if(phase==='option'){
   const option=one('[role="option"]',e=>e.innerText.trim()===searchType);
   if(!option)return {waiting:true};option.click();return {next:'fill'};
  }
  if(phase==='fill'){
   const input=one('input',e=>e.id.startsWith('searchValue_no_autofill_'));
   const radio=one('input[type="radio"]',e=>e.closest('mat-radio-button')?.innerText.trim()===comparison);
   if(!input||!radio)return {waiting:true};
   Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,query);
   input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));
   if(!radio.checked)radio.click();return {next:'submit'};
  }
  if(phase==='submit'){
   const input=one('input',e=>e.id.startsWith('searchValue_no_autofill_'));
   const button=one('button',e=>e.getAttribute('aria-label')==='Search records');
   if(!input||input.value!==query||!button||button.disabled)return {waiting:true};
   const radio=one('input[type="radio"]',e=>e.checked&&e.closest('mat-radio-button')?.innerText.trim()===comparison);
   if(!radio)return {error:'source_filter_changed'};
   button.click();return {next:'response'};
  }
  if(phase==='response')return {waiting:true};
  if(['licensing','rows','open','page-size-option','page-next'].includes(phase)){
   if([...document.querySelectorAll('[role="progressbar"]')].some(visible))return {waiting:true};
   const tab=one('[role="tab"]',e=>e.innerText.trim().startsWith('Licensing Results'));
   if(!tab)return {waiting:true};
   const match=/Licensing Results\s*\((\d+)\)/.exec(tab.innerText);
   if(!match||+match[1]!==expectedCount)return {waiting:true};
   if(tab.getAttribute('aria-selected')!=='true'){tab.click();return {next:'rows'};}
   // Material may retain the outgoing Business Results panel during its
   // transition. Bind to this selected licensing tab, not global panel disposal.
   const panelId=tab.getAttribute('aria-controls'),tabId=tab.id;
   const panels=[...document.querySelectorAll('[role="tabpanel"]')].filter(e=>e.id===panelId);
   if(!panelId||!tabId||panels.length!==1)return {error:'source_licensing_panel_binding_changed'};
   const panel=panels[0];
   if(panel.getAttribute('aria-labelledby')!==tabId)return {error:'source_licensing_panel_binding_changed'};
   if(panel.getAttribute('aria-hidden')!=='false'||!visible(panel))return {waiting:true};
   if(phase==='page-size-option'){
    const selects=[...panel.querySelectorAll('[role="combobox"]')].filter(e=>visible(e)&&e.getAttribute('aria-expanded')==='true');
    if(selects.length!==1)return {waiting:true};
    const optionsId=selects[0].getAttribute('aria-controls'),options=optionsId&&document.getElementById(optionsId);
    if(!options)return {waiting:true};
    const choices=[...options.querySelectorAll('[role="option"]')].filter(e=>visible(e)&&e.innerText.trim()==='100');
    if(choices.length!==1)return {waiting:true};
    choices[0].click();return {next:'rows'};
   }
   const tables=panel.querySelectorAll('table');
   if(tables.length!==1)return {waiting:true};
   const table=tables[0];
   const rows=[...table.querySelectorAll('tr')].filter(r=>visible(r)&&r.querySelector('td.mat-column-licenseNumber'));
   const forward=[...panel.querySelectorAll('button,a')].filter(e=>visible(e)
      &&/next page|load more|show more results/i.test((e.getAttribute('aria-label')||'')+' '+e.innerText));
   const hasNext=forward.some(e=>e.disabled!==true&&e.getAttribute('aria-disabled')!=='true');
   if(hasNext&&phase!=='page-next'){
    if(!Number.isInteger(expectedCount)||expectedCount>5000)return {error:'source_pagination_unverified'};
    const selects=[...panel.querySelectorAll('[role="combobox"]')].filter(visible);
    if(selects.length!==1)return {error:'source_pagination_unverified'};
    if(selects[0].innerText.trim()!=='100'){selects[0].click();return {next:'page-size-option'};}
    if(expectedCount<=100)return {error:'source_pagination_unverified'};
   }
   if(expectedCount>100){
    // The response includes the complete licensing array, while the source
    // renders at most 100 rows per page. Verify every page against that array;
    // a short reviewed alias must not become a negative from its first page.
    const paginator=panel.querySelector('mat-paginator');
    const range=/(\d+)\s*[–-]\s*(\d+)\s+of\s+(\d+)/.exec(paginator?.innerText||'');
    if(!range||+range[3]!==expectedCount)return {error:'source_pagination_unverified'};
    const offset=+range[1]-1,end=+range[2];
    if(phase==='page-next'){
     if(end!==pageOffset||forward.length!==1||!hasNext)return {error:'source_pagination_unverified'};
     forward[0].click();return {next:'rows'};
    }
    if(pageOffset===0&&offset>0){
     const back=[...panel.querySelectorAll('button')].filter(e=>visible(e)&&!e.disabled
      &&e.getAttribute('aria-disabled')!=='true'&&/previous page/i.test(e.getAttribute('aria-label')||''));
     if(back.length!==1)return {error:'source_pagination_unverified'};
     back[0].click();return {next:'rows'};
    }
    if(offset!==pageOffset)return {waiting:true};
    if(end!==Math.min(offset+100,expectedCount)||hasNext!==(end<expectedCount))return {error:'source_pagination_unverified'};
    if(rows.length!==end-offset)return {waiting:true};
    if(operation!=='discover')return {error:'source_selected_license_changed'};
    const rendered=rows.map(r=>({identifier:r.querySelector('td.mat-column-licenseNumber')?.innerText.trim()||'',name:r.querySelector('td.mat-column-licenseeName')?.innerText.trim()||''}));
    return {page:true,offset,count:expectedCount,rendered,hasNext,url};
   }
   if(expectedCount===0){
    if(rows.length||!/No Records Found/i.test(table.innerText))return {waiting:true};
    return {complete:true,count:0,url};
   }
   if(rows.length!==expectedCount)return {waiting:true};
   const rendered=rows.map(r=>({identifier:r.querySelector('td.mat-column-licenseNumber')?.innerText.trim()||'',name:r.querySelector('td.mat-column-licenseeName')?.innerText.trim()||''}));
   if(operation==='discover'||operation==='hydrate')return {complete:true,count:rows.length,rendered,url};
   const selected=rows.filter(r=>r.querySelector('td.mat-column-licenseNumber')?.innerText.trim()===target.identifier
      &&r.querySelector('td.mat-column-licenseeName')?.innerText.trim()===target.name);
   if(selected.length!==1)return {error:'source_selected_license_changed'};
   const link=selected[0].querySelector('td.mat-column-licenseeName a');
   if(!visible(link))return {error:'source_selected_link_missing'};
   link.click();return {next:'detail'};
  }
  return {error:'unknown_source_phase'};
 }
 function publicRows(body){
  if(!body||body.succeeded!==true||!Array.isArray(body.messages)||body.messages.length
     ||!body.data||Object.keys(body.data).sort().join(',')!=='businessResults,licensingResults'
     ||!Array.isArray(body.data.businessResults)||!Array.isArray(body.data.licensingResults)
     ||body.data.licensingResults.length>5000)throw Error('source_response_incomplete');
  const rows=body.data.licensingResults.map(r=>{
   if(!r||typeof r!=='object')throw Error('source_row_missing');
   const address=r.licenseeAddress;
   if(!address||typeof address!=='object')throw Error('source_address_missing');
   if(typeof r.licenseeName==='string'&&r.licenseeName.length>300)throw Error('source_row_invalid');
   // The visible licensing cell trims boundary whitespace; retain exact name content.
   return {licenseId:r.licenseId,licenseNumber:r.licenseNumber,licenseeName:typeof r.licenseeName==='string'?r.licenseeName.trim():r.licenseeName,
    licenseActivity:r.licenseActivity,licenseMultipleActivties:r.licenseMultipleActivties,
    effectiveDate:r.effectiveDate,licenseEndDate:r.licenseEndDate,
    licenseeAddress:Object.fromEntries(['streetAddress1','streetAddress2','city','state','zip5','country','fullAddress'].map(k=>[k,address[k]??null]))};
  });
  // Licensing includes short legacy housing and letter/hyphen permits. Retain
  // them for complete grid accounting; charity targets remain strictly checked.
  if(rows.some(r=>!/^[a-fA-F0-9-]{36}$/.test(r.licenseId)
     ||!/^\d{1,16}$/.test(r.licenseNumber)&&!(typeof r.licenseNumber==='string'
       &&r.licenseNumber.length>=5&&r.licenseNumber.length<=32&&/[A-Z]/.test(r.licenseNumber)
       &&r.licenseNumber.trim()===r.licenseNumber
       &&/\d/.test(r.licenseNumber)&&/^[A-Z0-9]+(?:-[A-Z0-9]+)*$/.test(r.licenseNumber))
     ||typeof r.licenseeName!=='string'||!r.licenseeName.trim()||r.licenseeName.length>300))throw Error('source_row_invalid');
  return rows;
 }
 function overbroadAlias(body,d,query){
  // Retain the complete-grid bound. Only a short alias with other full-name
  // searches in the same plan can switch to the state's Exact Match control.
  if(d.operation!=='discover'||! /^[A-Za-z]{2,3}$/.test(query)
     ||!d.terms.some(term=>(term.match(/[A-Za-z]{4,}/g)||[]).length>=2))return null;
  if(!body||body.succeeded!==true||!Array.isArray(body.messages)||body.messages.length
     ||!body.data||Object.keys(body.data).sort().join(',')!=='businessResults,licensingResults'
     ||!Array.isArray(body.data.businessResults)||!Array.isArray(body.data.licensingResults)
     ||body.data.licensingResults.length<=5000)return null;
  // Validate the actual rows in bounded chunks, without interpreting or
  // reporting the unenumerated broad grid as a completed organization search.
  for(let offset=0;offset<body.data.licensingResults.length;offset+=5000){
   publicRows({...body,data:{...body.data,licensingResults:body.data.licensingResults.slice(offset,offset+5000)}});
  }
  return {'Business Results':body.data.businessResults.length,'Licensing Results':body.data.licensingResults.length};
 }
 async function capture(d,sender,signal){
  const started=Date.now();let tab=null,owned=null,attached=false,closed=false,rail=null,current=null,end=d.expires_at*1000;
  const receipts=[],details=[];let completedSource=false,queueEnded=null,reusedInspectionRail=false;
  const check=()=>{if(closed||signal?.aborted)throw Error('source_cancelled');if(Date.now()>=end)throw Error('source_lookup_deadline');};
  const limited=async(p,label,ms=4000,late=null)=>{
   check();let timer,onAbort;
   try{return await Promise.race([
    Promise.resolve(p).then(value=>{if(closed||signal?.aborted||Date.now()>=end){late?.(value);throw Error('source_cancelled');}return value;}),
    new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('source_'+label+'_timeout')),Math.max(1,Math.min(ms,end-Date.now())));
     onAbort=()=>reject(Error('source_cancelled'));signal?.addEventListener('abort',onAbort,{once:true});})
   ]);}finally{clearTimeout(timer);if(onAbort)signal?.removeEventListener('abort',onAbort);}
  };
  const command=(method,params={})=>{check();return limited(chrome.debugger.sendCommand({tabId:tab.id},method,params),'command');};
  const observe=async args=>{
   const response=await command('Runtime.evaluate',{expression:`JSON.stringify((${pageStep.toString()})(${JSON.stringify(args)}))`,returnByValue:true});
   if(response.exceptionDetails)throw Error('source_dom_exception');
   return JSON.parse(response.result?.value||'null');
  };
  // Large native responses can remain active beyond twenty seconds. Measure
  // source inactivity with native timestamps; the original lookup end is final.
  const sourceProgress=params=>{
   const at=Number.isFinite(params.timestamp)&&Number.isFinite(current.native_started)
    ?current.submitted_at+params.timestamp-current.native_started:Date.now()/1000;
   const previous=current.progress_at??current.submitted_at;
   // Chrome's finish timestamp can precede the dispatch timestamps of its
   // already delivered header/body events. Older events cannot move the clock.
   if(at<previous)return;
   if(at-previous>=20)current.stalled=true;
   current.progress_at=Math.max(previous,at);
  };
  const responseStalled=()=>current.stalled||current.requestId&&!current.finished
   &&Number.isFinite(current.submitted_at)&&Date.now()/1000-(current.progress_at??current.submitted_at)>=20;
  const onEvent=(source,method,params)=>{
   if(closed||source.tabId!==tab?.id||!current)return;
   if(method==='Network.requestWillBeSent'&&params.request?.url===API&&params.request?.method==='POST'){
    try{
     const q=JSON.parse(params.request.postData||'{}');
     if(q.searchValue===current.query&&q.searchType===current.searchType&&q.matchType===current.comparison){
      if(current.requestId&&current.requestId!==params.requestId)current.error='source_duplicate_submission';
      else {current.requestId=params.requestId;current.submitted_at=Number.isFinite(params.wallTime)?params.wallTime:Date.now()/1000;
       current.native_started=params.timestamp;current.progress_at=current.submitted_at;}
     }
    }catch{/* No matching public query; no request headers or tokens are retained. */}
   }
   if(params.requestId!==current.requestId)return;
   if(method==='Network.responseReceived'){sourceProgress(params);current.status=params.response?.status;}
   if(method==='Network.dataReceived'&&Number.isFinite(params.dataLength)&&params.dataLength>0){
    sourceProgress(params);current.received_bytes=(current.received_bytes||0)+params.dataLength;
   }
   if(method==='Network.loadingFinished'){sourceProgress(params);current.finished=true;current.finished_at=current.progress_at;}
   if(method==='Network.loadingFailed')current.error='source_response_failed';
  };
  const pause=()=>new Promise(resolve=>setTimeout(resolve,100));
  const responseBody=async()=>{
   const response=await command('Network.getResponseBody',{requestId:current.requestId});
   return JSON.parse(response.base64Encoded?new TextDecoder('utf-8',{fatal:true})
    .decode(Uint8Array.from(atob(response.body),c=>c.charCodeAt(0))):response.body);
  };
  async function recoverLicensingGrid(original,seed){
   // BOSS can attach its entire corporate database to a small licensing
   // search. Keep the original Contains scope and enumerate that fresh grid;
   // retrieve every full license through the ordinary exact-number form.
   if(!seed?.counts)throw Error('source_cache_grid_unverified');
   let countObservation;const gridEnd=Math.min(end,Date.now()+4000);
   while(Date.now()<gridEnd){
    check();countObservation=await observe({phase:'grid-count'});
    if(countObservation?.error)throw Error(countObservation.error);
    const next=countObservation?.counts;
    if(Number.isSafeInteger(next?.['Licensing Results'])&&Number.isSafeInteger(next?.['Business Results'])
       &&JSON.stringify(next)!==JSON.stringify(seed.counts))break;
    await pause();
   }
   const counts=countObservation?.counts,count=counts?.['Licensing Results'];
   if(!seed?.counts||!Number.isSafeInteger(count)||count<0||count>20
      ||!Number.isSafeInteger(counts?.['Business Results'])||counts['Business Results']<0
      ||JSON.stringify(counts)===JSON.stringify(seed.counts))throw Error('source_cache_grid_unverified');
   let phase='licensing',enumerated=null;
   while(Date.now()<end){
    check();const value=await observe({phase,query:original.query,operation:'discover',expectedCount:count});
    if(value?.error)throw Error(value.error);
    if(value?.complete){if(value.count!==count)throw Error('source_cache_grid_unverified');enumerated=value.rendered||[];break;}
    if(value?.next){phase=value.next;continue;}
    await pause();
   }
   if(!enumerated||enumerated.length!==count||new Set(enumerated.map(r=>r.identifier)).size!==count
      ||enumerated.some(r=>!text(r.name)||!/^\d{1,16}$/.test(r.identifier)
       &&!(typeof r.identifier==='string'&&r.identifier.length<=32&&/[A-Z]/.test(r.identifier)
        &&/\d/.test(r.identifier)&&/^[A-Z0-9]+(?:-[A-Z0-9]+)*$/.test(r.identifier))))
    throw Error('source_cache_grid_unverified');
   const enumeratedAt=Date.now()/1000,rows=[],proofs=[];
   try{
    for(const ref of enumerated){
     current={query:ref.identifier,searchType:'LicenseNumber',comparison:'Exact',rendered:[]};
     let phase='type',hydrated=null,complete=false;
     while(Date.now()<end){
      check();if(current.error)throw Error(current.error);
      if(responseStalled())throw Error('source_response_timeout');
      if(phase==='response'&&current.finished){
       if(current.status!==200)throw Error('source_http_'+current.status);
       const found=publicRows(await responseBody());
       if(found.length!==1||found[0].licenseNumber!==ref.identifier||found[0].licenseeName!==ref.name)
        throw Error('source_cache_license_changed');
       hydrated=found[0];phase='licensing';
      }
      const value=await observe({phase,query:ref.identifier,operation:'hydrate',expectedCount:hydrated?1:undefined});
      if(value?.error)throw Error(value.error);
      if(value?.complete){
       if(!hydrated||value.count!==1||JSON.stringify(value.rendered)!==JSON.stringify([ref]))
        throw Error('source_cache_license_changed');
       rows.push(hydrated);proofs.push({identifier:ref.identifier,name:ref.name,http_status:200,
        comparison:'Exact Match',search_type:'License Number',count:1,
        submitted_at:current.submitted_at,completed_at:Date.now()/1000});complete=true;break;
      }
      if(value?.next){phase=value.next;continue;}
      await pause();
     }
     if(!complete)throw Error('source_lookup_deadline');
    }
   }finally{current=original;}
   check();return {rows,proof:{kind:'rendered-grid-exact-licenses-v1',before:seed.counts,after:counts,
    enumerated_at:enumeratedAt,enumerated,licenses:proofs}};
  }
  try{
   if(!valid(d))throw Error('invalid_source_request');
   rail=await takeInspectionRail(d,sender,signal);reusedInspectionRail=!!rail;
   if(!rail)rail=await CCSourceRail.acquire(sender,'DC',end-5000,d.run_id,signal);check();
   queueEnded=Date.now();
   if(auroraBackgroundTrial(sender))tab=await limited(chrome.tabs.create({windowId:sender.tab.windowId,url:SEARCH,active:false}),'create',12000,v=>chrome.tabs.remove(v.id).catch(()=>{}));
   else {owned=await limited(CCSourceRail.create(rail,{url:SEARCH,...(rail?.options||{type:'popup',focused:false,width:1280,height:1000})}),'create',12000,v=>chrome.windows.remove(v.id).catch(()=>{}));tab=owned?.tabs?.[0];}
   if(!Number.isInteger(tab?.id))throw Error('owned_source_unavailable');
   check();await limited(chrome.debugger.attach({tabId:tab.id},'1.3'),'attach',6000,()=>chrome.debugger.detach({tabId:tab.id}).catch(()=>{}));attached=true;
   await command('Page.enable');
   // BOSS returns business and licensing data in the same response. Preserve
   // that bounded payload until the ordinary form/response reader consumes it.
   chrome.debugger.onEvent.addListener(onEvent);await command('Network.enable',{
    maxTotalBufferSize:96*1024*1024,maxResourceBufferSize:64*1024*1024});
   const items=d.operation==='discover'?d.terms:d.targets;
   for(let i=0;i<items.length;i++){
    const target=d.operation==='inspect'?items[i]:null,query=target?target.identifier:items[i];
    current={query,searchType:target?'LicenseNumber':'BusinessName',comparison:target?'Exact':'Contains',rendered:[]};
    const seed=target?null:await observe({phase:'grid-seed'});
    // Retain the ordinary search form between queries. The detail reader uses
    // the source's Back button before the next exact license query.
    let phase='type',rows=null,completed=false;
    while(Date.now()<end){
     check();if(current.error)throw Error(current.error);
     if(responseStalled())throw Error('source_response_timeout');
     if(phase==='response'&&current.finished){
      if(current.status!==200)throw Error('source_http_'+current.status);
      let body;
      try{body=await responseBody();}
      catch(error){
       if(target||current.narrowing||!/Request content was evicted from inspector cache/.test(String(error.message)))throw error;
       const original=current,recovered=await recoverLicensingGrid(original,seed);
       receipts.push({term:query,url:SEARCH,search_type:'Business Name',comparison:'Contains',http_status:200,
        complete:true,count:recovered.rows.length,rows:recovered.rows,submitted_at:original.submitted_at,
        completed_at:Date.now()/1000,cache_recovery:recovered.proof});completed=true;break;
      }
      const wide=!target&&!current.narrowing?overbroadAlias(body,d,query):null;
      if(wide){current.pending_narrowing=wide;phase='narrowing-count';}
      else {rows=publicRows(body);phase='licensing';}
      if(target){
       const matches=rows.filter(r=>r.licenseNumber===target.identifier&&r.licenseeName===target.name&&r.licenseId===target.license_id);
       if(matches.length!==1)throw Error('source_selected_license_changed');
      }
     }
     if(phase==='narrowing-count'){
      const grid=await observe({phase,query,operation:d.operation});
      if(grid?.error)throw Error(grid.error);
      if(grid&&!grid.waiting&&SEARCHES.includes(grid.url)
         &&JSON.stringify(grid.counts)===JSON.stringify(current.pending_narrowing)){
       const narrowing={kind:'overbroad-short-alias-exact-v1',comparison:'Contains',http_status:200,
        counts:grid.counts,submitted_at:current.submitted_at,completed_at:Date.now()/1000};
       current={query,searchType:'BusinessName',comparison:'Exact',rendered:[],narrowing};
       rows=null;phase='fill';
      }
      await new Promise(resolve=>setTimeout(resolve,100));continue;
     }
     let observed;
     try{observed=await observe({phase,query,operation:d.operation,target,expectedCount:rows?.length,pageOffset:current.rendered.length,
       exactName:!target&&current.comparison==='Exact'});}
     catch(e){if(!/context.*destroyed|Cannot find.*context/i.test(e.message))throw e;}
     if(observed?.error)throw Error(observed.error);
     if(!target&&observed?.page){
      const expected=rows.slice(current.rendered.length,current.rendered.length+observed.rendered.length)
       .map(r=>({identifier:r.licenseNumber,name:r.licenseeName}));
      if(observed.offset!==current.rendered.length||!observed.rendered.length
        ||JSON.stringify(observed.rendered)!==JSON.stringify(expected))throw Error('source_rendered_rows_changed');
      current.rendered.push(...observed.rendered);
      if(observed.hasNext)phase='page-next';
      else observed={...observed,complete:true,rendered:current.rendered};
     }
     if(target&&phase==='detail'&&observed?.public_text){
      // Photograph the native detail while it is already open. The master
      // still selects the license; this private cache cannot decide identity.
      try{
       const lines=observed.public_text.split('\n').map(s=>s.trim()).filter(Boolean);
       const value=label=>lines[lines.indexOf(label)+1];
       const date=/^(\d\d)\/(\d\d)\/(\d{4})$/.exec(value('Expiration Date')||'');
       const binding={state:'DC',operation:'detail',url:SEARCH,ein:d.ein,run_id:d.run_id,
        issued_at:d.issued_at,expires_at:d.expires_at,name:target.name,identifier:target.identifier,
        raw_status:value('License Status'),expiration:date?`${date[3]}-${date[1]}-${date[2]}`:''};
       const before=CCDCSource.fields(observed.url,observed.public_text,binding);
       if(before&&Date.now()+1000<end){
        await command('Emulation.setDeviceMetricsOverride',{width:1280,height:1600,deviceScaleFactor:1,mobile:false});
        const frame=async phase=>{const r=await command('Runtime.evaluate',{
         expression:`JSON.stringify((${CCDCSource.pageStep.toString()})(${JSON.stringify({phase,d:binding})}))`,returnByValue:true});
         if(r.exceptionDetails)throw Error('snapshot_dom_exception');return JSON.parse(r.result?.value||'null');};
        const positioned=await frame('capture_position');
        const atStart=m=>m?.position?.x===0&&m.position.y===0&&m.position.content.every(e=>e.x===0&&e.y===0);
        if(!positioned?.capture_fit?.ok||!atStart(positioned)
          ||JSON.stringify(CCDCSource.fields(positioned.url,positioned.text,binding))!==JSON.stringify(before))throw Error('snapshot_fields_clipped_or_changed');
        const options={format:'jpeg',quality:80,captureBeyondViewport:false,fromSurface:true};
        const shot=await limited(CCDCSource.paintedPixels(tab.id,options,{deadline:end,alive:()=>!closed&&!signal?.aborted}),'inspection_snapshot',3000);
        const after=await frame('metadata');check();
        if(!shot?.data||shot.data.length>4000000||after?.url!==positioned.url||!after.capture_fit?.ok||!atStart(after)
           ||after.position.width!==positioned.position.width
           ||JSON.stringify(CCDCSource.fields(after.url,after.text,binding))!==JSON.stringify(before))throw Error('snapshot_binding_changed');
        pruneSnapshots();inspectedSnapshots.set(snapshotKey(binding,sender),{ein:d.ein,issued_at:d.issued_at,expires_at:d.expires_at,
         until:(d.issued_at+120)*1000,url:after.url,public_text:after.text,source_fields:before,
         source_panel:after.capture_fit.panel,image:shot.data,
         captured_at:Date.now()/1000,navigation_started_at:started/1000});pruneSnapshots();
       }
      }catch{/* A failed optional photo cannot manufacture or discard a source detail. */}
      details.push({...observed,observed_at:Date.now()/1000});completed=true;break;
     }
     if(!target&&observed?.complete){
      if(observed.count!==rows.length||(rows.length&&JSON.stringify(observed.rendered)!==JSON.stringify(rows.map(r=>({identifier:r.licenseNumber,name:r.licenseeName})))))throw Error('source_rendered_rows_changed');
      receipts.push({term:query,url:observed.url,search_type:'Business Name',comparison:current.narrowing?'Exact Match':'Contains',http_status:200,
       complete:true,count:rows.length,rows,submitted_at:current.submitted_at,completed_at:Date.now()/1000,
       ...(current.narrowing?{narrowing:current.narrowing}:{})});completed=true;break;
     }
     if(observed?.next)phase=observed.next;
     await new Promise(resolve=>setTimeout(resolve,100));
    }
    if(!completed)throw Error('source_lookup_deadline');
   }
   check();completedSource=true;return {ok:true,request:d,...(d.operation==='discover'?{receipts}:{details}),
    timing:{seconds:(Date.now()-started)/1000,queue_seconds:(queueEnded-started)/1000,active_seconds:(Date.now()-queueEnded)/1000,inspection_handoff_reused:reusedInspectionRail}};
  }catch(error){return {ok:false,reason:String(error.message||'source_unavailable').slice(0,100),request:d,
    completed_searches:receipts.length,completed_details:details.length,receipts,details,
    ...(current?.requestId?{source_response_progress:{received_bytes:current.received_bytes||0,
     response_finished:current.finished===true,http_status:current.status??null,
     elapsed_seconds:Date.now()/1000-current.submitted_at,
     idle_seconds:Date.now()/1000-(current.progress_at??current.submitted_at)}}:{}),
    timing:{seconds:(Date.now()-started)/1000,queue_seconds:((queueEnded??Date.now())-started)/1000,
     active_seconds:queueEnded===null?0:(Date.now()-queueEnded)/1000,inspection_handoff_reused:reusedInspectionRail}};}
  finally{
   closed=true;chrome.debugger.onEvent.removeListener(onEvent);
   const cleanup=[];
   if(attached&&tab)cleanup.push(chrome.debugger.detach({tabId:tab.id}).catch(()=>{}));
   if(owned)cleanup.push(chrome.windows.remove(owned.id).catch(()=>{}));else if(tab)cleanup.push(chrome.tabs.remove(tab.id).catch(()=>{}));
   let cleanupTimer;await Promise.race([Promise.allSettled(cleanup),new Promise(resolve=>{cleanupTimer=setTimeout(resolve,500);})]);clearTimeout(cleanupTimer);
   // Keep only the existing background position through the same run's short
   // interpretation/capture handoff. No source tab, extra slot or new clock.
   if(rail&&!(completedSource&&holdCaptureRail(d,sender,rail)))await CCSourceRail.release(rail);
  }
 }
 return {valid,pageStep,publicRows,overbroadAlias,capture,holdCaptureRail,takeCaptureRail,takeInspectionRail,takeInspectedSnapshot,pendingCaptureRails:()=>captureRails.size};
})();
if(typeof module!=='undefined')module.exports=CCDCBossDiscovery;
if(typeof chrome!=='undefined')chrome.runtime.onMessage.addListener((message,sender,respond)=>{
 if(message?.action!=='cc-dc-boss-capability'||sender.id!==chrome.runtime.id||sender.frameId!==0||!sender.tab)return;
 try{if(new URL(sender.url).origin!=='https://charityclarity-final-four-29-2.onrender.com')return;}catch{return;}
 respond({ok:true,capability:'dc-boss-discovery-v1',panel_reader:'selected-licensing-panel-v6'});
});
