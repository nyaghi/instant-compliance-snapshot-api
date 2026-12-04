/* Tennessee collector: public table and modal fixtures, no browser/network. */
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(process.env.CC_TEST_TRIAL_DIR?path.join(process.env.CC_TEST_TRIAL_DIR,'registry-content.js'):path.join(__dirname,'../browser-connector/registry-content.js'),'utf8')
 .replace('  async function handle(m) {','  globalThis.testTN={tnPage,tnFields,tnFinancials,tnSearch,tnDetail,get diagnostics(){return tnLastDiagnostics;}};\n  async function handle(m) {');
const columns=[null,'Id','Id','FileNumber','DisplayName','OtherNames','Status','City','StateName','StateCode','RegistrationDate'];
const national=['Details','unused summary','2162','CO2559','YWCA USA, INC.',"YOUNG WOMEN'S CHRISTIAN ASSOCIATION OF THE UNITED STATES OF AMERICA, INC.\nYWCA OF THE U.S.A.",'Active','WASHINGTON','DC','DC','5/12/1995'];
const local=['Details','unused summary','3596572','CO224','YWCA NASHVILLE & MIDDLE TENNESSEE','','Active','NASHVILLE','TN','TN','11/14/1985'];
function fixture({rows=[local,national],activity=true,ready=true,responseDelay=100,detailId='CO2559',targetId='CO2559',detailName='YWCA USA, INC.',queryName='YWCA',address='1400 I STREET NW, SUITE 540 WASHINGTON DC 20005',expiration='12/31/2026',periods=['06/30/2024','06/30/2025'],count=2,financialTab=true,officersTab=true,closeDelay=0,closedInitially=true,earlyDialog=false,ignoredDetailClicks=0,detailDelay=50,detailLoading=false,changedQueryOnClick=false,changedRowOnClick=false,pageErrorOnClick=null,watchAvailable=true,requestStatus=200,headerStatus=null,omitCompletion=false,firstTransferError=false,wrongPageStart=false,pageSizes=true}={}) {
 let clock=1000,serial=0,loading=false,doneRows=[],dialogVisible=!closedInitially,opened=[],detailClicks=0;
 let pageNumber=1,pageSize=10,sizeMenu=false;
 const events=new Map(),observers=new Set(),root={},errorListeners=new Set(),messageListeners=new Set();let watchId=null;
 const later=(fn,ms)=>{let id=++serial;events.set(id,{fn,at:clock+ms});return id;};
 const target={nodeType:1,closest:()=>({}),matches:()=>false,querySelector:()=>null};
 const mask={nodeType:1,matches:s=>s==='.k-loading-mask',querySelector:()=>null,getClientRects:()=>loading?[{}]:[]};
 const mutate=(added=[])=>{for(const o of [...observers])o.fn([{type:'childList',target,addedNodes:added,removedNodes:[]}]);};
 class Input {get value(){return this.v||'';}set value(v){this.v=v;}dispatchEvent(){}}
 const inputs=Object.fromEntries(['Name','Filenumber','City'].map(k=>[k,new Input()]));
 const txt=innerText=>({innerText});
 const h4s=[txt(''),txt(address),txt('ERIC ROSENBERG'),txt('(480) 699-8270'),
  txt('Status: Active'),txt('CO Number: '+detailId),txt('Registration Date: 05/12/1995'),txt('Expiration Date: '+expiration)];
 const financial={querySelectorAll:q=>q==='thead th'?[txt('Fiscal Year End'),txt('Total Revenue')]:periods.map(p=>({children:[txt(p),txt('$12,345')]}))};
 const financialLink={innerText:`Financials (${count})`,parentElement:{getAttribute:()=> 'true'},click:()=>{}};
 const officersLink={innerText:'Officers (1)',parentElement:{getAttribute:()=> 'true'},click:()=>{}};
 const dialog={getClientRects:()=>dialogVisible?[{}]:[],parentElement:{querySelector:()=>({click:()=>{later(()=>{dialogVisible=false;mutate();},closeDelay);}})},
  querySelector:q=>q==='h2'?txt(detailName):q==='#DetailsTabStrip-1'?{querySelector:()=>financial}:null,
  querySelectorAll:q=>q==='h4'?h4s:q==='.col-md-6 > h4'?h4s.slice(0,4):q==='#DetailsTabStrip > li > a'?[...(financialTab?[financialLink]:[]),...(officersTab?[officersLink]:[])]:[]};
 const table={querySelectorAll:q=>q==='thead th'?columns.map(c=>({getAttribute:()=>c})):doneRows.map(cells=>({children:cells.map(txt),
  querySelectorAll:q=>q==='button'?[{innerText:'Details',click:()=>{detailClicks++;
   if(pageErrorOnClick)for(const listener of errorListeners)listener({message:pageErrorOnClick,error:{name:'TypeError'}});
   if(detailClicks<=ignoredDetailClicks){
   if(changedQueryOnClick)later(()=>{inputs.Name.value='DIFFERENT QUERY';mutate();},100);
   if(changedRowOnClick)later(()=>{doneRows=doneRows.map(r=>r[3]===targetId?r.map((v,i)=>i===6?'Changed':v):r);mutate();},100);
   return;}
   opened.push(cells[3]);if(earlyDialog){dialogVisible=true;mutate();}if(watchId)phase('started');if(detailLoading){loading=true;mutate([mask]);}
   if(firstTransferError&&detailClicks===1){
     later(()=>{loading=false;phase('abort');phase('finished',{http_status:0});},100);
     return;
   }
   if(headerStatus!==null&&watchId)phase('headers',{http_status:headerStatus});
   later(()=>{loading=false;dialogVisible=true;mutate();if(watchId&&!omitCompletion)phase('finished',{http_status:requestStatus,retry_after_ms:7000});},detailDelay);}}]:[]}))};
 function renderPage(number, size) {
  loading=true;mutate([mask]);
  later(()=>{pageNumber=number;pageSize=size;doneRows=rows.slice((number-1)*size,number*size);
    loading=false;mutate();},responseDelay);
 }
 const sizeOption={innerText:'100',getClientRects:()=>sizeMenu?[{}]:[],click:()=>{sizeMenu=false;renderPage(1,100);}};
 const grid={closest:()=>({}),get innerText(){return doneRows.length?'Public search results':'No Records Available';},
  querySelector:q=>{
   if(q==='table[role="grid"]')return table;
   if(q==='.k-pager-info'){
    const start=(pageNumber-1)*pageSize+1+(wrongPageStart&&pageNumber>1?1:0);
    return txt(doneRows.length?`${start} - ${start+doneRows.length-1} of ${rows.length} items`:'No items to display');
   }
   if(q==='[aria-current="page"]')return txt(doneRows.length?String(pageNumber):'0');
   if(q==='[role="combobox"][aria-label="Page sizes drop down"]'&&pageSizes)return {getClientRects:()=>[{}],click:()=>{sizeMenu=true;}};
   const delta=q==='button[aria-label="Go to the next page"]'?1:q==='button[aria-label="Go to the previous page"]'?-1:0;
   return delta?{click:()=>renderPage(pageNumber+delta,pageSize),getAttribute:()=>String(pageNumber+delta<1||(pageNumber+delta-1)*pageSize>=rows.length)}:null;
  }};
 const search={innerText:'Search',disabled:false,getClientRects:()=>ready?[{}]:[],click:()=>{
  if(activity&&!dialogVisible)renderPage(1,10);
 }};
 const document={documentElement:root,readyState:'complete',querySelector:q=>q==='#KendoWindowLevel1'?dialog:q.startsWith('input[id^=')?inputs[q.match(/="([^_]+)_/)[1]]:null,
  querySelectorAll:q=>q==='[role="option"]'?[sizeOption]:q==='.k-grid'?[grid]:q==='button[id^="Search_"]'?[search]:(q==='[id^="SearchResults_"] .k-loading-mask'||q==='.k-loading-mask')?[mask]:[]};
 const phase=(name,extra={})=>{for(const fn of [...messageListeners])fn({source:win,origin:'https://tncab.tnsos.gov',data:{channel:'cc-final-four-tn-phase-v1',direction:'response',id:watchId,phase:name,...extra}});};
 const win={addEventListener:(type,fn)=>{if(type==='error')errorListeners.add(fn);if(type==='message')messageListeners.add(fn);},
  removeEventListener:(type,fn)=>{if(type==='error')errorListeners.delete(fn);if(type==='message')messageListeners.delete(fn);},
  postMessage:m=>{if(m.direction!=='request')return;if(m.operation==='watch'&&watchAvailable){watchId=m.id;phase('ready');}if(m.operation==='stop')watchId=null;}};win.top=win;
 const context={window:win,document,location:{origin:'https://tncab.tnsos.gov'},Date:{now:()=>clock},crypto:{randomUUID:()=> 'fixture'},
  HTMLInputElement:Input,HTMLSelectElement:class{},Event:class{},
  MutationObserver:class{constructor(fn){this.fn=fn;}observe(){observers.add(this);}disconnect(){observers.delete(this);}},
  setTimeout:later,clearTimeout:id=>events.delete(id),chrome:{runtime:{id:'fixture',onMessage:{addListener:()=>{}}}}};
 vm.createContext(context);vm.runInContext(source,context);
 async function drive(p) {let done=false,value,error;p.then(v=>{done=true;value=v;},e=>{done=true;error=e;});
  for(let n=0;!done&&n<1000;n++){for(let i=0;i<20;i++)await Promise.resolve();if(done)break;const next=[...events].sort((a,b)=>a[1].at-b[1].at)[0];assert.ok(next);events.delete(next[0]);clock=next[1].at;next[1].fn();}
  assert.ok(done);assert.equal(observers.size,0);assert.equal(errorListeners.size,0);assert.equal(messageListeners.size,0);if(error)throw error;return value;
 }
 return {api:context.testTN,drive,inputs,h4s,dialog,grid,table,opened,get clicks(){return detailClicks;},get time(){return clock;},
  search:()=>drive(context.testTN.tnSearch({state:'TN',operation:'search',name:queryName},clock+45000)),
  observedSearch:()=>drive(context.testTN.tnSearch({state:'TN',operation:'search',name:queryName},clock+45000,
    {command:'submitted',name:queryName,deadline:clock+60000})),
  detail:()=>drive(context.testTN.tnDetail({state:'TN',operation:'detail',identifier:targetId},clock+45000))};
}
test('Tennessee retains national and local candidates with separate CO identifiers',async()=>{const f=fixture(),r=await f.search();assert.equal(r.total,2);assert.deepEqual(Array.from(r.rows,x=>x.identifier),['CO224','CO2559']);assert.equal(r.rows[1].aliases.length,2);assert.ok(!JSON.stringify(r).includes('unused summary'));});
test('large Tennessee search captures all 947 rows and can open a bound later-page detail',async()=>{
 const rows=Array.from({length:947},(_,i)=>i===241?national:local.map((field,col)=>col===3?`CO${30000+i}`:field));
 const f=fixture({rows,queryName:'CLU'}), result=await f.search();
 assert.equal(result.total,947);
 assert.equal(result.rows.length,947);
 assert.equal(new Set(Array.from(result.rows,row=>row.identifier)).size,947);
 assert.equal((await f.detail()).fields['CO Number'],'CO2559');
 assert.deepEqual(f.opened,['CO2559']);
});
test('large grid without a page-size control and a discontinuous grid fail conservatively',async()=>{
 const rows=Array.from({length:947},(_,i)=>local.map((field,col)=>col===3?`CO${30000+i}`:field));
 await assert.rejects(fixture({rows,pageSizes:false}).search(),/REGISTRY_TN_RESULT_LIMIT/);
 await assert.rejects(fixture({rows,wrongPageStart:true}).search(),/REGISTRY_TN_PAGINATION_INCOMPLETE/);
 await assert.rejects(fixture({rows:[...rows,...rows.slice(0,54)]}).search(),/REGISTRY_TN_RESULT_LIMIT/);
});
test('initial zero grid cannot become Not Registered before source completion',async()=>{const f=fixture({rows:[],activity:false});await assert.rejects(f.search(),/SEARCH_NOT_STARTED/);});
test('completed zero results require the count, zero page, and explicit empty marker',async()=>{const f=fixture({rows:[]});assert.equal((await f.search()).total,0);});
test('verification/form readiness failure is distinct from no records',async()=>{const f=fixture({ready:false});await assert.rejects(f.search(),/VERIFICATION_OR_FORM_PENDING/);});
test('response after the original command deadline is not accepted',async()=>{const f=fixture({responseDelay:47000});await assert.rejects(f.search(),/RESPONSE_PENDING/);});
test('late submitted Tennessee search requires a complete source grid within its outer deadline',async()=>{
 const names=process.env.CC_GATE_REPAIR_ROSTER?JSON.parse(fs.readFileSync(process.env.CC_GATE_REPAIR_ROSTER,'utf8')):[{name:'SONGS OF LOVE'}];
 for(const {name} of names){
  const empty=fixture({queryName:name,rows:[],responseDelay:51926});
  assert.equal((await empty.observedSearch()).total,0);
  const positive=fixture({queryName:name,rows:[national],responseDelay:51926});
  assert.equal((await positive.observedSearch()).rows[0].identifier,'CO2559');
 }
 await assert.rejects(fixture({rows:[],responseDelay:61000}).observedSearch(),/RESPONSE_PENDING/);
 await assert.rejects(fixture({rows:Array(11).fill(local),responseDelay:51926}).observedSearch(),/PAGINATION_INCOMPLETE/);
});
test('the next alias waits for the prior detail modal to finish closing',async()=>{const f=fixture({closedInitially:false,closeDelay:350});assert.equal((await f.search()).total,2);});
test('a normal delayed modal close can complete inside the original command budget',async()=>{const f=fixture({closedInitially:false,closeDelay:5000});assert.equal((await f.search()).total,2);});
test('a modal that never closes cannot submit or accept a new search',async()=>{const f=fixture({closedInitially:false,closeDelay:50000});await assert.rejects(f.search(),/DETAIL_CLOSE_PENDING/);});
test('duplicate CO identifiers make the result set incomplete',async()=>{const f=fixture({rows:[national,national]});await assert.rejects(f.search(),/PAGINATION_INCOMPLETE/);});
test('detail selects the requested national CO record, not the first local chapter',async()=>{const f=fixture();await f.search();const r=await f.detail();assert.deepEqual(f.opened,['CO2559']);assert.equal(r.fields.Address,'1400 I STREET NW, SUITE 540 WASHINGTON DC 20005');assert.equal(r.fields['Expiration Date'],'12/31/2026');assert.equal(r.fields.financial_count,2);assert.equal(r.fields.financial_periods[1],'06/30/2025');assert.ok(!JSON.stringify(r).includes('ERIC ROSENBERG'));assert.ok(!JSON.stringify(r).includes('$12,345'));});
test('wrong CO detail is not completed evidence',async()=>{const f=fixture({detailId:'CO999'});await f.search();await assert.rejects(f.detail(),/RESPONSE_INCOMPLETE/);});
test('a unique printed Tennessee detail address survives a disagreement with the search grid',async()=>{
 const address='1808 ASTON AVENUE, SUITE 230 CARLSBAD CA 92008';
 const f=fixture({address});await f.search();const r=await f.detail();
 if(process.env.CC_TEST_TRIAL_DIR)assert.equal(r.fields.Address,address);
});
test('incomplete optional financial table preserves core status but not a filed period',async()=>{const f=fixture({count:25});await f.search();const r=await f.detail();assert.equal(r.complete,true);assert.equal(r.fields.Status,'Active');assert.equal(r.fields.financial_count,-1);assert.equal(r.fields.financial_periods.length,0);});
test('a fully loaded Mount Mercy detail with only Officers has confirmed empty financial history',async()=>{
 const mount=['Details','','','CO34720','MOUNT MERCY UNIVERSITY','','Active','','','','08/22/2019'];
 const f=fixture({rows:[mount],queryName:'Mount Mercy University',targetId:'CO34720',detailId:'CO34720',detailName:'MOUNT MERCY UNIVERSITY',address:'1330 ELMHURST DRIVE CEDAR RAPIDS IA 52402',expiration:'',financialTab:false});
 await f.search();const r=await f.detail();assert.equal(r.fields.financial_count,0);assert.equal(r.fields.financial_history_absent,true);assert.deepEqual(Array.from(r.fields.financial_periods),[]);
});
test('an independent Officers-only Tennessee detail follows the same empty-history rule',async()=>{
 const school=['Details','','','CO15634','WILLIAM AND MARY BUSINESS SCHOOL FOUNDATION','','Active','WILLIAMSBURG','VA','VA','09/28/2010'];
 const f=fixture({rows:[school],queryName:'William and Mary Business School',targetId:'CO15634',detailId:'CO15634',detailName:'WILLIAM AND MARY BUSINESS SCHOOL FOUNDATION',address:'101 UKROP WAY WILLIAMSBURG VA 23186',expiration:'',financialTab:false});
 await f.search();const r=await f.detail();assert.equal(r.fields.financial_count,0);assert.equal(r.fields.financial_history_absent,true);
});
test('a modal with no tab strip is incomplete, not an empty filing history',async()=>{
 const f=fixture({financialTab:false,officersTab:false,expiration:''});await f.search();const r=await f.detail();
 assert.equal(r.fields.financial_count,-1);assert.equal(r.fields.financial_history_absent,undefined);
});
test('unobserved identifier cannot open any record',async()=>{const f=fixture();await assert.rejects(f.detail(),/DETAIL_NOT_OBSERVED/);assert.equal(f.opened.length,0);});
test('candidate Tennessee access remains absent from approved installed manifest',()=>{const m=fs.readFileSync(path.join(__dirname,'../browser-connector/manifest.json'),'utf8');assert.ok(!m.includes('tncab.tnsos.gov'));});

test('one ignored Tennessee Details click recovers on the same observed identity',async()=>{
 const f=fixture({ignoredDetailClicks:1});await f.search();const r=await f.detail();
 assert.equal(r.fields['CO Number'],'CO2559');assert.equal(f.clicks,2);
 assert.deepEqual(f.opened,['CO2559']);
});
test('independent exact legal record recovers without accepting a similarly named affiliate',async()=>{
 const row=['Details','','','CO50375','LAHEY CLINIC, INC.','','Expired','BURLINGTON','Massachusetts','MA','1/10/2023'];
 const f=fixture({rows:[row],targetId:'CO50375',detailId:'CO50375',detailName:row[4],queryName:row[4],ignoredDetailClicks:1});
 await f.search();const r=await f.detail();assert.equal(r.fields['CO Number'],'CO50375');assert.equal(f.clicks,2);
});
test('an observable pending detail or wrong visible identity is never clicked twice',async()=>{
 const pending=fixture({detailDelay:5000,detailLoading:true});await pending.search();await pending.detail();assert.equal(pending.clicks,1);
 const wrong=fixture({detailId:'CO999'});await wrong.search();await assert.rejects(wrong.detail(),/RESPONSE_INCOMPLETE/);assert.equal(wrong.clicks,1);
});
test('changed Tennessee search or row cancels the unstarted-click recovery',async()=>{
 for(const change of [{changedQueryOnClick:true},{changedRowOnClick:true}]){
  const f=fixture({ignoredDetailClicks:5,...change});await f.search();
  await assert.rejects(f.detail(),/DETAIL_NOT_STARTED/);assert.equal(f.clicks,1);assert.deepEqual(f.opened,[]);
 }
});
test('Tennessee recovery repeats at most once and keeps the original 25-second detail deadline',async()=>{
 const f=fixture({ignoredDetailClicks:5});await f.search();const start=f.time;
 await assert.rejects(f.detail(),/DETAIL_RETRY_NOT_STARTED/);
 assert.equal(f.clicks,2);assert.equal(f.time-start,25000);assert.deepEqual(f.opened,[]);
});
test('Tennessee diagnostics retain only lifecycle facts and a sanitized public-error category',async()=>{
 const f=fixture({ignoredDetailClicks:5,pageErrorOnClick:'Cannot read dataItem; private contact and token must not be retained'});
 await f.search();await assert.rejects(f.detail(),/DETAIL_RETRY_NOT_STARTED/);
 const entries=f.api.diagnostics;
 assert.equal(entries.find(e=>e.phase==='public-error').category,'grid-binding');
 assert.equal(entries.at(-1).elapsed_ms,25000);assert.ok(entries.length<=16);
 const serialized=JSON.stringify(entries);
 for(const value of ['private contact','token','ERIC ROSENBERG','CO2559','YWCA','1400 I STREET'])assert.ok(!serialized.includes(value));
 assert.equal(f.clicks,2);
});
test('Tennessee diagnostic observation does not add clicks or delay a completed detail',async()=>{
 const f=fixture();await f.search();const start=f.time;await f.detail();
 assert.equal(f.clicks,1);assert.equal(f.time-start,50);
 assert.deepEqual(Array.from(f.api.diagnostics,e=>e.phase),['detail-start','prior-closed','detail-click','request-started','request-finished','detail-ready']);
});
test('a slow real detail request without any loading mask is never clicked twice',async()=>{
 const f=fixture({detailDelay:5000,detailLoading:false});await f.search();const start=f.time;
 const result=await f.detail();assert.equal(result.complete,true);assert.equal(f.clicks,1);assert.equal(f.time-start,5000);
});
test('a failed observed HTTP request cannot turn visible stale detail fields into evidence',async()=>{
 const f=fixture({requestStatus:500});await f.search();await assert.rejects(f.detail(),/RESPONSE_INCOMPLETE/);assert.equal(f.clicks,1);
});

test('HTTP429 stops detail collection immediately and retains only the public retry interval',async()=>{
 const f=fixture({requestStatus:429});await f.search();const start=f.time;
 await assert.rejects(f.detail(),error=>error.message==='REGISTRY_TN_RATE_LIMITED'&&error.retryAfterMs===7000);
 assert.equal(f.clicks,1);assert.equal(f.time-start,50);
 assert.equal(f.api.diagnostics.at(-1).phase,'detail-incomplete');
});
test('missing observer retains one ordinary detail action and never authorizes a blind retry',async()=>{
 const positive=fixture({watchAvailable:false});await positive.search();assert.equal((await positive.detail()).complete,true);assert.equal(positive.clicks,1);
 const ignored=fixture({watchAvailable:false,ignoredDetailClicks:5});await ignored.search();await assert.rejects(ignored.detail(),/DETAIL_NOT_STARTED/);assert.equal(ignored.clicks,1);
});
test('observer readiness cannot start a detail after the existing command deadline',async()=>{
 const f=fixture({watchAvailable:false});await f.search();
 await assert.rejects(f.drive(f.api.tnDetail({state:'TN',operation:'detail',identifier:'CO2559'},f.time+100)),/RESPONSE_INCOMPLETE/);
 assert.equal(f.clicks,0);
});

test('observed headers and newly rendered exact detail survive delayed completion delivery',async()=>{
 const f=fixture({headerStatus:200,omitCompletion:true});
 await f.search();const result=await f.detail();
 assert.equal(result.fields['CO Number'],'CO2559');assert.equal(f.clicks,1);
});
test('absent response, wrong identity and failed headers cannot supply a status',async()=>{
 for(const variant of [{},{headerStatus:503},{headerStatus:200,detailName:'OTHER ENTITY'},{headerStatus:200,detailId:'CO101'}]){
   const f=fixture({omitCompletion:true,...variant});
   await f.search();const start=f.time;await assert.rejects(f.detail(),/DETAIL_RESPONSE_PENDING/);
   assert.equal(f.clicks,1);assert.equal(f.time-start,25000);
 }
});
test('one confirmed abort can recover the identical observed row within its original deadline',async()=>{
 const f=fixture({firstTransferError:true});
 await f.search();const start=f.time;const result=await f.detail();
 assert.equal(f.clicks,2);assert.equal(result.fields['CO Number'],'CO2559');assert.ok(f.time-start<25000);
});
if(process.env.CC_TN_ROSTER){
 test('recorded organization names keep exact CO and reject foreign detail during missed completion',async()=>{
  const orgs=JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER,'utf8')).slice(0,100);
  assert.equal(new Set(orgs.map(o=>o.ein)).size,100);
  for(const [i,o] of orgs.entries()){
   const id='CO'+(100000+i),row=['Details','','',id,o.name,'','Active','BOSTON','Massachusetts','MA','1/1/2025'];
   for(const foreign of [false,true]){
    const f=fixture({queryName:o.name,targetId:id,rows:[row],detailId:foreign?'CO999999':id,
      detailName:o.name,headerStatus:200,omitCompletion:true});
    await f.search();
    if(foreign)await assert.rejects(f.detail(),/DETAIL_RESPONSE_PENDING/);
    else assert.equal((await f.detail()).fields['CO Number'],id);
    assert.equal(f.clicks,1);
   }
  }
 });
}

test('slow TN responses keep one search and one detail inside the existing command deadline',async()=>{
 const f=fixture({responseDelay:37000,headerStatus:200,detailLoading:true,detailDelay:27000});
 const start=f.time;assert.equal((await f.search()).total,2);assert.equal(f.time-start,37000);
 const detailStart=f.time;
 assert.equal((await f.detail()).fields['CO Number'],'CO2559');
 assert.equal(f.time-detailStart,27000);assert.equal(f.clicks,1);
});
test('TN deadline and incomplete transfers never authorize a match',async()=>{
 const end=fixture({responseDelay:49000});
 await assert.rejects(end.search(),/RESPONSE_PENDING/);assert.equal(end.time,46000);
 for(const options of [{headerStatus:200,detailDelay:34000},{detailDelay:27000},
   {headerStatus:200,detailDelay:27000,detailName:'OTHER'},{headerStatus:503,detailDelay:27000}]){
  const f=fixture({...options,detailLoading:true});await f.search();const start=f.time;
  await assert.rejects(f.detail(),/RESPONSE_(?:PENDING|INCOMPLETE)/);assert.ok(f.time-start<=33000);assert.equal(f.clicks,1);
 }
});
if(process.env.CC_TN_ROSTER)test('100 recorded organizations recover delayed matching TN source fields once',async()=>{
 const orgs=JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER,'utf8')).slice(0,100);
 assert.equal(new Set(orgs.map(o=>o.ein)).size,100);
 for(const [i,{name}] of orgs.entries()){
  const id='CO'+(100000+i),row=['Details','','',id,name,'','Active','BOSTON','Massachusetts','MA','1/1/2025'];
  const f=fixture({queryName:name,targetId:id,rows:[row],detailId:id,detailName:name,
   responseDelay:37000,headerStatus:200,detailLoading:true,detailDelay:27000});
  assert.equal((await f.search()).total,1);assert.equal((await f.detail()).fields.Name,name);assert.equal(f.clicks,1);
 }
});

if(process.env.CC_TN_ROSTER)test('quiet TN waits for a bound detail with and without a dialog before headers',async()=>{
 const orgs=JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER,'utf8')).slice(0,100);
 assert.equal(new Set(orgs.map(o=>o.ein)).size,100);
 for(const [i,{name}] of orgs.entries()){
  const id='CO'+(100000+i),row=['Details','','',id,name,'','Active','BOSTON','Massachusetts','MA','1/1/2025'];
  for(const earlyDialog of [true,false]) for(const mode of ['matched','wrong CO','never received']){
   const f=fixture({queryName:name,targetId:id,rows:[row],detailId:mode==='wrong CO'?'CO999999':id,earlyDialog,
    detailName:name,detailDelay:mode==='never received'?45000:27000});
   await f.search();const start=f.time;
   const detail=f.drive(f.api.tnDetail({state:'TN',operation:'detail',identifier:id},start+45000,true));
   if(mode==='matched')assert.equal((await detail).fields['CO Number'],id);
   else await assert.rejects(detail,/RESPONSE_(?:PENDING|INCOMPLETE)/);
   assert.equal(f.clicks,1);assert.ok(f.time-start<=33000);
  }
 }
});

if(process.env.CC_TN_ROSTER)test('late quiet detail completes once within its own job and retains the matching CO',async()=>{
 const roster=JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER,'utf8')).slice(0,100);
 assert.equal(new Set(roster.map(r=>r.ein)).size,100);
 for(const [i,{name}] of roster.entries()){
  const id='CO'+(100000+i),row=['Details','','',id,name,'','Active','BOSTON','Massachusetts','MA','1/1/2025'];
  for(const outcome of ['matching','wrong CO','late']){
   const f=fixture({queryName:name,targetId:id,rows:[row],detailId:outcome==='wrong CO'?'CO999999':id,
    detailName:name,detailDelay:outcome==='late'?48000:38000});
   await f.search();const start=f.time;
   const detail=f.drive(f.api.tnDetail({state:'TN',operation:'detail',identifier:id},start+55000,true));
   if(outcome==='matching')assert.equal((await detail).fields['CO Number'],id);
   else await assert.rejects(detail,/RESPONSE_(?:PENDING|INCOMPLETE)/);
   assert.equal(f.clicks,1);assert.ok(f.time-start<=43000);
  }
 }
});

test('CO recovery uses only the official number field and rejects changed, empty or ambiguous results',
 {skip:!process.env.CC_TEST_TRIAL_DIR},async()=>{
  const orgs=process.env.CC_TN_ROSTER?JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER,'utf8')):[{name:"Children's Hunger Fund"}];
  for(const [i,org] of orgs.entries()){
    const id='CO'+(100000+i),row=[...national];row[3]=id;row[4]=org.name;
    const lookup={state:'TN',operation:'search',identifier:id};
    for(const rows of [[row],[],[row,local],[local]]){
      const f=fixture({rows,detailId:id,targetId:id,detailName:org.name});
      const search=f.drive(f.api.tnSearch(lookup,f.time+45000));
      if(rows.length===1&&rows[0]===row){
        assert.equal((await search).rows[0].identifier,id);
        assert.equal(f.inputs.Name.value,'');assert.equal(f.inputs.Filenumber.value,id);
        const detail=await f.detail();assert.equal(detail.fields['CO Number'],id);assert.equal(detail.fields.Name,org.name);
      }else await assert.rejects(search,/REGISTRY_TN_DETAIL_CHANGED/);
    }
  }
});
