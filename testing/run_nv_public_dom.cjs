/* Candidate collector against observed public DOM shapes, with timed renders.
   This does not load the extension or control a live browser. */
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const original=fs.readFileSync(process.env.CC_TEST_TRIAL_DIR?path.join(process.env.CC_TEST_TRIAL_DIR,'registry-content.js'):path.join(__dirname,'../browser-connector/registry-content.js'),'utf8');
const expose=code=>code.replace('  async function handle(m) {','  globalThis.testNV = {wait,nvInputSettle,setNvDiagnosticId:value=>nvDiagnosticId=value,nvSelectSearchMode,nvPage,nvPages,nvExpandSearchPage,nvFields,nvReservationFields,nvChanged,nvSearch,nvDetail,nvReturnSearch,registryDocumentReady,handle};\n  async function handle(m) {');
const source=expose(original);

test('invalid completed pager reports its exact structural predicate and stays inconclusive',async()=>{
 const h=fixture(),table=h.context.document.querySelectorAll('casex-data-table')[0];
 const read=table.querySelector;
 table.querySelector=q=>q==='kendo-datapager-info'?{innerText:'unrecognized pager'}:read(q);
 await assert.rejects(h.search(),error=>{
  assert.match(error.message,/REGISTRY_NV_PAGINATION_INCOMPLETE/);
  assert.equal(error.nvSearchDispatch.http_status,200);
  assert.equal(error.nvSearchDispatch.grid_contract.reason,'pager_range_missing');
  assert.equal(error.nvSearchDispatch.grid_contract.rows,2);
  assert.equal(Object.hasOwn(error.nvSearchDispatch.grid_contract,'name'),false);
  return true;
 });
 assert.equal(h.clicks,1);
});

test('initial search clicks the currently bound button after the HTTP observer attaches',async()=>{
 const orgs=process.env.CC_OK_TEST_ROSTER
   ? JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')) : [{name:'YWCA USA, Inc'}];
 for(const {name} of orgs){
  const h=fixture({rows:[]});
  const doc=h.context.document,win=h.context.window,all=doc.querySelectorAll,post=win.postMessage;
  let replaced=false,detachedClicks=0;
  const old={...all('button')[0],click:()=>detachedClicks++};
  doc.querySelectorAll=q=>q==='button'&&!replaced?[old]:all(q);
  win.postMessage=m=>{if(m.operation==='watch')replaced=true;post(m);};
  const result=await h.drive(h.api.nvSearch({state:'NV',operation:'search',name},h.time+45000));
  assert.equal(result.total,0,name);
  assert.equal(detachedClicks,0,name);
  assert.equal(h.clicks,1,name);
  assert.equal(h.submitted[0].name,name);
 }
});

test('Nevada detail and transitional routes are not ready public search forms',()=>{
 const h=fixture();
 for(const hash of ['screen=NameReservationDetails&id=fixture','screen=Manage-Business&id=fixture',
   'screen=ExistingBusinessFilings','screen=external-GenericFilingsSearch&tabRoute=agent','']) {
  h.context.location.hash=hash;
  assert.equal(h.api.registryDocumentReady(),false,hash);
 }
});
test('NV rejects the retired Contains command without claiming search coverage',async()=>{
 const query={state:'NV',operation:'search',name:'Casey Foundation',search_mode:'CONTAINS'};
 for(const rows of [[],observed]) {
  const h=fixture({rows});
  await assert.rejects(h.drive(h.api.nvSearch(query,h.time+45000)),/REGISTRY_COMMAND_INVALID/);
  assert.equal(h.clicks,0);
  assert.equal(h.pagingClicks,0);
  const ordinary=await h.drive(h.api.nvSearch({state:'NV',operation:'search',name:'Annie E. Casey Foundation'},h.time+45000));
  assert.equal(ordinary.total,rows.length);
  assert.equal(h.mode,'STARTS_WITH');
 }
});

const headers=['Entity Name','NV Business Id #','Entity No.','Entity Type','Registered Agent Name','Formation Date','Status'];
const observed=[
 ['MAKE-A-WISH FOUNDATION OF AMERICA','NV19931054903','C6989-1993','Foreign Non-Profit Corporation (80)','C T CORPORATION SYSTEM**','06/16/1993 12:00 AM','Permanently Revoked'],
 ['MAKE-A-WISH FOUNDATION OF AMERICA','NV20121738342','E0634302012-0','Foreign Non-Profit Corporation (80)','REGISTERED AGENT SOLUTIONS, INC.*','12/10/2012 09:44 AM','Active'],
 ['MAKE-A-WISH FOUNDATION OF NORTHERN NEVADA, INC.','NV19821011791','C6552-1982','Domestic Non-Profit Corporation (82)','ALLISON MACKENZIE, LTD.','11/05/1982 12:00 AM','Dissolved'],
 ['MAKE-A-WISH NEVADA','NV19961252237','C26637-1996','Domestic Non-Profit Corporation (82)','Walls Law Firm','12/27/1996 12:00 AM','Active']
];

test('NV current blank-type issued rows remain unclassified until their observed details are read',async()=>{
 const cases=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/nv-public-type-gap-20261015.json'),'utf8')).cases;
 for(const c of cases){
  const h=fixture({rows:c.rows});Object.assign(h.fieldValues,c.fields);
  const result=await h.drive(h.api.nvSearch({state:'NV',operation:'search',name:c.organization_name},h.time+45000));
  assert.equal(result.complete,true);assert.equal(result.rows[0].entity_type,'');
  assert.equal(result.rows[0].entity_number,c.rows[0][2]);
  assert.ok(!('status' in result.rows[0]));
  const detail=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:c.fields['NV Business ID']},h.time+45000,{skipHistory:true}));
  assert.equal(detail.fields['Entity Type'],'Charitable Solicitation Registration Statement');
  assert.deepEqual(h.opened,[c.fields['NV Business ID']]);
 }
});

test('NV blank type still rejects missing status, entity number and malformed or absent issued identity',async()=>{
 const row=['Independent Charity','NV20261234567','E12345672026-3','','','10/01/2026','Registered'];
 for(const [field,value] of [[0,''],[1,'12345'],[2,''],[2,'not-an-entity'],[6,'']]){
  const changed=[...row];changed[field]=value;
  await assert.rejects(fixture({rows:[changed]}).search(),/RESULTS_INCOMPLETE/);
 }
 const absent=[...row];absent[1]='';absent[2]='';await assert.rejects(fixture({rows:[absent]}).search(),/RESULTS_INCOMPLETE/);
});
test('Nevada document readiness waits for the business form after the page shell loads',()=>{
 const h=fixture(),read=h.context.document.querySelector;
 h.context.document.querySelector=()=>null;assert.equal(h.api.registryDocumentReady(),false);
 h.context.document.querySelector=read;assert.equal(h.api.registryDocumentReady(),true);
 h.context.document.readyState='loading';assert.equal(h.api.registryDocumentReady(),false);
});
test('Nevada form readiness includes the hydrated Starts With search-type control',()=>{
 const h=fixture(),read=h.context.document.querySelectorAll;
 h.context.document.querySelectorAll=q=>q==='[role="combobox"]'?[]:read(q);
 assert.equal(h.api.registryDocumentReady(),false);
 h.context.document.querySelectorAll=read;assert.equal(h.api.registryDocumentReady(),true);
});

test('Nevada accepts a restored STARTS_WITH label only with the selected public choice identity',async()=>{
 const h=fixture(),read=h.context.document.querySelectorAll;
 const selected={options:[],getAttribute:k=>k==='data-value'?'STARTS_WITH':null,querySelector:()=>({})};
 const raw={innerText:'STARTS_WITH\nRemove item',getAttribute:()=>null,querySelector:()=>selected};
 h.context.document.querySelectorAll=q=>q==='[role="combobox"]'?[raw]:read(q);
 assert.equal(h.api.registryDocumentReady(),true);
 const result=await h.search();assert.equal(result.total,4);assert.equal(h.clicks,1);
 raw.querySelector=()=>null;assert.equal(h.api.registryDocumentReady(),false);
 raw.querySelector=()=>({...selected,getAttribute:()=> 'CONTAINS'});assert.equal(h.api.registryDocumentReady(),false);
 raw.querySelector=()=>({...selected,querySelector:()=>null});assert.equal(h.api.registryDocumentReady(),false);
});
test('Nevada visible inputs and search type are not ready while the initial loader remains visible',()=>{
 const h=fixture(),read=h.context.document.querySelectorAll;
 h.context.document.querySelectorAll=q=>q==='.app-loader-pane .circle-loader'?[{getClientRects:()=>[{}]}]:read(q);
 assert.equal(h.api.registryDocumentReady(),false);
 h.context.document.querySelectorAll=read;assert.equal(h.api.registryDocumentReady(),true);
});
function fixture({rows=observed,activity=true,responseDelay=100,timerClamp=0,truncate=false,duplicate=false,oldPageDelay=80,detailId=null,returnFormDelay=600,returnName=null,returnRows=null,returnAttribute=null,repeatSearchActivity=true,replaceSearchOnInput=false,returnGridDelay=0,resetOnReturn=false,transientBlankMs=0,replayButtonDelay=0,idResult=null,unrelatedMutations=false,ignoredSearches=0,changedQueryBeforeRetry=false,pageSizeControl=false,initialPageSize=2,pagingMissing=0,resizeIgnored=false,resizeTotalDrift=false,reservation=false,exactRows=null,ignoreModeChange=false,ignoredDetailClicks=0,changedDetailQuery=false,detailRenderDelay=0,nativeBroadTotal=null,script=source}={}) {
 let clock=1000,serial=0,listener,loading=false,rendered=[],page=1,detail=false,searchClicks=0,opened=[],formReady=true,returnResultsClicks=0,returnSearchClicks=0;
 let pageSize=initialPageSize,sizeMenu=false,resizeClicks=0,detailClicks=0;
 let broadRows=rows;const submitted=[];let searchMode='STARTS_WITH',modeMenu=false,modeClicks=0,pagingClicks=0;
 const totalRows=()=>searchMode==='STARTS_WITH'&&nativeBroadTotal!==null?nativeBroadTotal:rows.length;
 const tasks=new Map(),observers=new Set(),root={hasAttribute:()=>false};
 const schedule=(fn,ms)=>{let id=++serial;tasks.set(id,{at:clock+ms,fn});return id;};
 const node=selector=>({nodeType:1,matches:s=>s.split(',').map(x=>x.trim()).includes(selector),querySelector:()=>null,closest:s=>s.includes(selector)?{}:null});
 const gridTarget=node('casex-data-table'),loader=node('.circle-loader');
 const mutate=(target=gridTarget,addedNodes=[],removedNodes=[])=>{for(const o of [...observers])o.fn([{type:'childList',target,addedNodes,removedNodes}]);};
 if(unrelatedMutations)for(let ms=50;ms<=4000;ms+=50)schedule(()=>mutate(root),ms);
 const render=()=>{rendered=rows.slice((page-1)*pageSize,page*pageSize);if(duplicate&&page===2)rendered=rows.slice(0,pageSize);if(pagingMissing&&page>1)rendered=rendered.slice(0,-pagingMissing);loading=false;mutate(gridTarget,[],[loader]);};
 let httpStatus=200,watch=null;const messageListeners=new Set();
 const httpEvent=(phase,extra={})=>{if(watch)for(const fn of [...messageListeners])fn({source:win,origin:'https://orion.nv.gov',data:{...watch,direction:'response',phase,...extra}});};
 const begin=()=>{if(!activity)return;httpEvent('started');loading=true;mutate(root,[loader]);schedule(()=>{httpEvent('finished',{http_status:httpStatus});render();},responseDelay);};
 let buttonCurrent=true,staleClicks=0;
 class Input {get value(){return this.v||'';}set value(v){this.v=v;}dispatchEvent(){if(replayButtonDelay && returnResultsClicks){searchButton.disabled=true;schedule(()=>{searchButton.disabled=false;mutate();},replayButtonDelay);}if(replaceSearchOnInput){buttonCurrent=false;schedule(()=>{buttonCurrent=true;mutate();},100);}}}
 const inputs=Object.fromEntries(['entityName','entityNumber','nvBusinessId'].map(k=>[k,new Input()]));
 const searchButton={innerText:'Search',getClientRects:()=>[{}],disabled:false,click:()=>{
  page=1;searchClicks++;
  const id=inputs.nvBusinessId.value;
  submitted.push({id,name:inputs.entityName.value,mode:searchMode});
  const source=exactRows||broadRows;
  rows=id?(idResult||source.filter(row=>row[1]===id)):searchMode==='EXACT_MATCH'?(exactRows||[]):broadRows;
  if(changedQueryBeforeRetry&&searchClicks===1)schedule(()=>{inputs.entityName.value='OTHER ENTITY';mutate();},1000);
  if(searchClicks>ignoredSearches&&(searchClicks===1||repeatSearchActivity))begin();
 }};
 const staleButton={...searchButton,click:()=>staleClicks++};
 const textEl=innerText=>({innerText,querySelector:()=>null,getAttribute:()=>null});
 const labels={STARTS_WITH:'Starts With',EXACT_MATCH:'Exact Match',CONTAINS:'Contains'};
 const searchCombo={isConnected:true,get innerText(){return labels[searchMode];},
  getClientRects:()=>!detail&&formReady?[{}]:[],getAttribute:()=>null,
  querySelector:q=>q==='select[name="data[searchType]"]'?{disabled:false,options:Object.keys(labels).map(value=>({value,disabled:false}))}:null,
  click:()=>{modeMenu=true;mutate();},querySelectorAll:q=>q==='[role="option"]'?Object.keys(labels).map(mode=>({
    textContent:labels[mode],
    getAttribute:k=>k==='data-value'?mode:null,getClientRects:()=>modeMenu?[{}]:[],click:()=>{modeMenu=!modeMenu;mutate();},
    dispatchEvent:event=>{
      if(event.type!=='mousedown'||!event.bubbles||event.button!==0)return;
      modeClicks++;modeMenu=false;if(!ignoreModeChange)searchMode=mode;mutate();
    }})):[]};
 const backButton={innerText:'Return To Results',getClientRects:()=>[{}],click:()=>{
  detail=false;formReady=false;context.location.hash='screen=external-GenericFilingsSearch&tabRoute=business';mutate();
  if(returnGridDelay){rendered=[];schedule(render,returnGridDelay);}
  schedule(()=>{formReady=true;
   if(resetOnReturn) {
    const prior={rows,rendered,page,name:inputs.entityName.value,searchMode};
    rows=[];rendered=[];page=1;inputs.entityName.value='';inputs.nvBusinessId.value='';searchMode='STARTS_WITH';
    if(transientBlankMs)schedule(()=>{
     ({rows,rendered,page,searchMode}=prior);inputs.entityName.value=prior.name;mutate();
    },transientBlankMs);
   }
   if(returnName!==null)inputs.entityName.value=returnName;if(returnRows)rendered=returnRows;
   if(returnAttribute){for(const o of [...observers])if(o.options.attributes&&(!o.options.attributeFilter||o.options.attributeFilter.includes(returnAttribute)))o.fn([{type:'attributes',attributeName:returnAttribute,target:root}]);}
   else mutate();},returnFormDelay);
 }};
 const returnSearchButton={...backButton,innerText:'Return To Search',click:()=>{returnSearchClicks++;backButton.click();}};
 const originalBackClick=backButton.click;backButton.click=()=>{returnResultsClicks++;originalBackClick();};
 const fieldValues={'Entity Name':observed[1][0],'NV Business ID':detailId||observed[1][1],'Entity Status':'Active','Entity Type':observed[1][3],FEIN:'-',
  'Solicits Charitable Contribution?':'No','IRS Registered Name':'-','Campaign Name':'-','Formation Date in Nevada':'12/10/2012',
  'Annual Renewal Due Date/Expiration Date':'12/31/2026'};
 const paragraphs=()=>[...Object.entries(fieldValues).map(([label,value])=>({tagName:'P',querySelector:q=>q==='strong'?textEl(label):null,nextElementSibling:{tagName:'P',innerText:value}})),
  {tagName:'H4',innerText:'Agent Information'},
  {tagName:'P',querySelector:()=>textEl('NV Business ID'),nextElementSibling:{tagName:'P',innerText:'AGENT-ID'}},
  {tagName:'P',querySelector:()=>textEl('Entity Status'),nextElementSibling:{tagName:'P',innerText:'Inactive'}}];
 const reservationFields={'Reserved Name':rows[0]?.[0]||'','Entity Number':rows[0]?.[1]||'','Status':'Expired','Formation Date':'02/04/2019','Expiration Date':''};
 const form={querySelectorAll:q=>reservation?(q==='h4'?[textEl('Name Reservation Information'),textEl('Linked Entity Information')]:[
  ...Object.entries(reservationFields).map(([label,value])=>({tagName:'P',querySelector:s=>s==='strong'?textEl(label):null,nextElementSibling:{tagName:'P',innerText:value}})),
  {tagName:'H4',innerText:'Linked Entity Information'},{tagName:'P',innerText:'This name reservation has not been linked to a business'},
  {tagName:'H4',innerText:'Filing Information'}]):q==='h4'?[textEl('Entity Information'),textEl('Agent Information')]:paragraphs()};
 const grid={getAttribute:k=>k==='aria-rowcount'?String(rendered.length+1):null,
  querySelector:q=>q==='.k-grid-norecords'&&!rendered.length?{}:null,
  querySelectorAll:q=>{
   if(q==='[role="columnheader"]')return headers.map(h=>({getAttribute:k=>k==='aria-label'?h:null}));
   if(q==='tbody > tr[role="row"]')return rendered.map(cells=>{
    const tr={get isConnected(){return !detail && rendered.includes(cells);},querySelectorAll:q=>q==='[role="gridcell"]'?cells.map(v=>({innerText:v,querySelector:()=>textEl(': '+v)})):[]};
    tr.querySelector=q=>q==='[role="gridcell"]'?{}:q==='[role="gridcell"] a'?{innerText:cells[0],click:()=>{
     detailClicks++;
     if(detailClicks<=ignoredDetailClicks){if(changedDetailQuery)schedule(()=>{inputs.entityName.value='DIFFERENT ORGANIZATION';mutate();},1000);return;}
     opened.push(cells[1]);context.location.hash='screen='+(reservation?'NameReservationDetails':'Manage-Business')+'&id=fixture';
     const renderDetail=()=>{detail=true;fieldValues['NV Business ID']=detailId||cells[1];fieldValues['Entity Status']=cells[6];mutate();};
     if(detailRenderDelay)schedule(renderDetail,detailRenderDelay);else {detail=true;fieldValues['NV Business ID']=detailId||cells[1];fieldValues['Entity Status']=cells[6];schedule(()=>mutate(),10);}
    }}:null;
    return tr;
   });
   throw Error('Unexpected grid selector '+q);
  }};
 const pager={getAttribute:k=>k==='aria-label'?`Page ${page} of ${Math.max(1,Math.ceil(totalRows()/pageSize))}`:null};
 const sizeCombo={getClientRects:()=>[{}],querySelector:q=>q==='.k-input-value-text'?textEl(String(pageSize)):null,
  getAttribute:k=>k==='aria-controls'&&sizeMenu?'page-sizes':null,click:()=>{sizeMenu=true;mutate();}};
 const sizeOptions={getClientRects:()=>sizeMenu?[{}]:[],getAttribute:k=>k==='role'?'listbox':null,
  querySelectorAll:q=>q==='[role="option"]'?[25,50,100].map(n=>({innerText:String(n),getClientRects:()=>[{}],click:()=>{
   resizeClicks++;sizeMenu=false;if(resizeIgnored)return;page=1;pageSize=n;schedule(render,responseDelay);
  }})):[]};
 const table={querySelectorAll:q=>q==='h4'?[textEl('Search Results')]:[],querySelector:q=>{
  if(q==='[role="grid"]')return grid;
  if(q==='kendo-datapager')return rendered.length?pager:null;
  if(q==='kendo-datapager-info')return textEl(`${(page-1)*pageSize+1} - ${(page-1)*pageSize+rendered.length} of ${totalRows()+(resizeTotalDrift&&resizeClicks?1:0)} items`);
  if(q==='kendo-datapager [role="combobox"][aria-label="items per page"]')return pageSizeControl?sizeCombo:null;
  if(q==='button[aria-label="Go to the next page"]')return {disabled:truncate,getAttribute:()=>truncate?'true':'false',click:()=>{
   page++;pagingClicks++;mutate();schedule(render,oldPageDelay);
  }};
  if(q==='button[aria-label="Go to the previous page"]')return {disabled:false,click:()=>{page--;schedule(render,oldPageDelay);}};
  return null;
 }};
 // Native ORION readiness also checks visible geometry and hit targets. Model
 // these DOM methods rather than allowing an absent mock method to abort it.
 const interactive=[searchCombo,inputs.entityName,searchButton];
 interactive.forEach((el,i)=>{el.getBoundingClientRect=()=>({left:i*100,top:0,width:80,height:20});el.contains=other=>other===el;});
 for(const input of Object.values(inputs))input.getClientRects=()=>!detail&&formReady?[{}]:[];
 const doc={documentElement:root,readyState:'complete',elementFromPoint:x=>doc.querySelectorAll('.app-loader-pane .circle-loader').length?loader:interactive[Math.floor(x/100)]||null,getElementById:id=>id==='page-sizes'&&sizeMenu?sizeOptions:null,querySelectorAll:q=>{
  if(q==='casex-data-table tbody tr[role="row"], casex-data-table .k-grid-norecords')return [];
  if(q==='casex-data-table')return detail?[]:[table];
  if(q==='[role="tab"]')return [{innerText:'Business',getAttribute:()=> 'true'}];
  if(q==='[role="combobox"]')return !detail&&formReady?[searchCombo]:[textEl('STARTS_WITH')];
  if(q==='button')return detail?(reservation?[{...backButton,innerText:'Back'}]:[backButton,returnSearchButton]):[buttonCurrent?searchButton:staleButton];
  if(q==='.app-loader-pane .circle-loader')return loading?[{getClientRects:()=>[{}]}]:[];
  if(q==='[role="form"]')return detail?[form]:[];
  if(q==='div,span,p')return [];
  throw Error('Unexpected document selector '+q);
 },querySelector:q=>!detail&&q.startsWith('input[id$=')?inputs[q.match(/-([A-Za-z]+)"/)[1]]:null};
 const win={addEventListener:(type,fn)=>messageListeners.add(fn),removeEventListener:(type,fn)=>messageListeners.delete(fn),postMessage:m=>{
  if(m.channel!=='cc-nv-search-http-v1'||m.direction!=='request')return;
  if(m.operation==='watch'){watch=m;schedule(()=>httpEvent('ready'),0);}
  if(m.operation==='stop'&&watch?.id===m.id)watch=null;
 }};win.top=win;
 const context={window:win,document:doc,location:{origin:'https://orion.nv.gov',hash:'screen=external-GenericFilingsSearch&tabRoute=business',href:'https://orion.nv.gov/portal/public/#/public/nvsos/en/CaseXscreen?screen=Manage-Business&id=d1b62c76-d5af-4ff3-b07d-038b7fa8d854'},
  Date:{now:()=>clock},crypto:{randomUUID:()=> 'fixture'},HTMLInputElement:Input,HTMLSelectElement:class{},Event:class{},
  MouseEvent:class{constructor(type,options){this.type=type;Object.assign(this,options);}},
  MutationObserver:class{constructor(fn){this.fn=fn;}observe(root,options){this.options=options;observers.add(this);}disconnect(){observers.delete(this);}},
  setTimeout:(fn,ms)=>schedule(fn,Math.max(ms,timerClamp)),clearTimeout:id=>tasks.delete(id),
  chrome:{runtime:{id:'test-extension',sendMessage:message=>new Promise(resolve=>schedule(()=>resolve({ok:message.action==='nv-input-settle'}),200)),onMessage:{addListener:fn=>listener=fn}}}};
 vm.createContext(context);vm.runInContext(script,context);
 async function drive(promise) {
  let done=false,value,error;promise.then(v=>{value=v;done=true;},e=>{error=e;done=true;});
  for(let n=0;!done&&n<1000;n++) {
   for(let i=0;i<15;i++)await Promise.resolve();
   if(done)break;
   const next=[...tasks].sort((a,b)=>a[1].at-b[1].at)[0];assert.ok(next,'pending collector has event');tasks.delete(next[0]);clock=next[1].at;next[1].fn();
  }
  assert.ok(done);assert.equal(observers.size,0);if(error)throw error;return value;
 }
 return {context,drive,submitted,nextRows:value=>{broadRows=value;},api:context.testNV,get opened(){return opened;},get detailClicks(){return detailClicks;},get clicks(){return searchClicks;},get returnResultsClicks(){return returnResultsClicks;},get returnSearchClicks(){return returnSearchClicks;},get modeClicks(){return modeClicks;},get modeMenuOpen(){return modeMenu;},get pagingClicks(){return pagingClicks;},get mode(){return searchMode;},get resizeClicks(){return resizeClicks;},get pageSize(){return pageSize;},get staleClicks(){return staleClicks;},get time(){return clock;},
  search:(budget=45000)=>drive(context.testNV.nvSearch({state:'NV',operation:'search',name:'MAKE-A-WISH'},clock+budget)),
  setHttpStatus:value=>{httpStatus=value;},
  detail:()=>{detail=true;context.location.hash='screen=Manage-Business&id=fixture';return context.testNV.nvFields('NV20121738342');},fieldValues,reservationFields,grid};
}

test('Nevada opens an observed matching reservation, binds its identity and returns using Back',async()=>{
 const row=['CCA','C20190204-2019','C20190204-2019','','','','Expired'];
 const h=fixture({rows:[row],reservation:true});await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[1]},h.time+45000));
 assert.equal(result.fields['Entity Number'],row[1]);assert.equal(result.fields['Reserved Name'],'CCA');
 assert.equal(result.fields['Linked Entity Information'],'This name reservation has not been linked to a business');
 assert.ok(!('filings' in result));assert.equal(h.opened.length,1);
 await h.drive(h.api.nvReturnSearch(h.time+10000));assert.equal(h.api.registryDocumentReady(),true);
});

test('Nevada never reads a reservation as corporate status or accepts a changed reservation identity',async()=>{
 const row=['Example Charity','NR20230725-22746','NR20230725-22746','','','','Expired'];
 const h=fixture({rows:[row],reservation:true});await h.search();
 h.reservationFields['Entity Number']='C20190204-2019';
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[1]},h.time+3000)),/REGISTRY_NV_DETAIL_FIELDS_INCOMPLETE/);
 assert.equal(h.api.nvFields(row[1]),null);
});

test('Nevada retries one unstarted detail click against the same observed row',async()=>{
 const h=fixture({rows:[observed[1]],ignoredDetailClicks:1});await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},h.time+10000));
 assert.equal(result.complete,true);assert.equal(h.detailClicks,2);assert.deepEqual(h.opened,[observed[1][1]]);
});
test('Nevada cannot retry an unstarted detail after the search identity changes',async()=>{
 const h=fixture({rows:[observed[1]],ignoredDetailClicks:1,changedDetailQuery:true});await h.search();
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},h.time+10000)),/DETAIL_NAVIGATION_NOT_STARTED/);
 assert.equal(h.detailClicks,1);assert.equal(h.opened.length,0);
});
test('Nevada never retries navigation that started but is still mounting detail fields',async()=>{
 const h=fixture({rows:[observed[1]],detailRenderDelay:5000});await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},h.time+10000));
 assert.equal(result.complete,true);assert.equal(h.detailClicks,1);
});
test('Nevada does not extend the original detail deadline or repeat more than once',async()=>{
 const h=fixture({rows:[observed[1]],ignoredDetailClicks:5});await h.search();const end=h.time+5000;
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},end)),/DETAIL_NAVIGATION_NOT_STARTED/);
 assert.equal(h.time,end);assert.equal(h.detailClicks,2);
});

function manyPublicRows(n){return Array.from({length:n},(_,i)=>['Example Chapter '+i,'NV'+String(20000000+i),'E123456789-0','Foreign Non-Profit Corporation (80)','','01/01/2020','Active']);}

const adaptiveQuery={state:'NV',operation:'search',name:'Example',exact_above:20};
test('master-authorized broad Nevada query switches to Exact Match before paging and binds five complete rows',async()=>{
 const h=fixture({rows:manyPublicRows(5463),exactRows:manyPublicRows(5),initialPageSize:25});
 const result=await h.drive(h.api.nvSearch(adaptiveQuery,h.time+45000));
 assert.equal(result.total,5);assert.equal(result.broad_total,5463);assert.equal(result.search_mode,'EXACT_MATCH');
 assert.deepEqual(JSON.parse(JSON.stringify(result.query)),adaptiveQuery);assert.equal(h.clicks,2);assert.equal(h.modeClicks,1);assert.equal(h.pagingClicks,0);
 assert.equal(h.api.registryDocumentReady(),true);
});
test('Nevada changes the public mode without opening or reopening the animated menu',async()=>{
 const h=fixture({rows:manyPublicRows(21),exactRows:[],initialPageSize:25});
 const combo=h.context.document.querySelectorAll('[role="combobox"]')[0];
 combo.click=()=>{throw Error('Opening the menu is unnecessary');};
 await h.drive(h.api.nvSearch(adaptiveQuery,h.time+45000));
 assert.equal(h.mode,'EXACT_MATCH');assert.equal(h.modeMenuOpen,false);
 await h.search();assert.equal(h.mode,'STARTS_WITH');assert.equal(h.modeMenuOpen,false);
});
test('Nevada refuses a mode option with a changed public label or disabled state',async()=>{
 for(const changed of ['label','disabled']){
  const h=fixture({rows:manyPublicRows(21),exactRows:[],initialPageSize:25});
  const combo=h.context.document.querySelectorAll('[role="combobox"]')[0],read=combo.querySelectorAll;
  combo.querySelectorAll=q=>read(q).map(option=>option.getAttribute('data-value')!=='EXACT_MATCH'?option:{...option,
   textContent:changed==='label'?'Different mode':option.textContent,
   getAttribute:k=>changed==='disabled'&&k==='aria-disabled'?'true':option.getAttribute(k)});
  await assert.rejects(h.drive(h.api.nvSearch(adaptiveQuery,h.time+45000)),/MODE_MENU_INCOMPLETE/);
  assert.equal(h.mode,'STARTS_WITH');assert.equal(h.clicks,1);
 }
});
test('Nevada small result set stays Starts With and an ordinary command is never narrowed',async()=>{
 for(const size of [0,5,20]){
  const h=fixture({rows:manyPublicRows(size),initialPageSize:25});
  const r=await h.drive(h.api.nvSearch(adaptiveQuery,h.time+45000));
  assert.equal(r.total,size);assert.equal(r.search_mode,'STARTS_WITH');assert.equal(r.broad_total,null);assert.equal(h.clicks,1);assert.equal(h.modeClicks,0);
 }
 const h=fixture({rows:manyPublicRows(21),initialPageSize:25});assert.equal((await h.search()).total,21);assert.equal(h.modeClicks,0);
});
test('a second Nevada search explicitly resets Exact Match to Starts With before evaluating its threshold',async()=>{
 const h=fixture({rows:manyPublicRows(21),exactRows:[],initialPageSize:25});
 const r=await h.drive(h.api.nvSearch(adaptiveQuery,h.time+45000));assert.equal(r.total,0);assert.equal(r.search_mode,'EXACT_MATCH');
 const ordinary=await h.search();assert.equal(ordinary.total,21);assert.equal(h.mode,'STARTS_WITH');assert.equal(h.modeClicks,2);
});
test('ignored Exact Match selection or absent fresh response is incomplete, never an empty successful result',async()=>{
 for(const opts of [{ignoreModeChange:true},{repeatSearchActivity:false}]){
  const h=fixture({rows:manyPublicRows(21),exactRows:[],initialPageSize:25,...opts});
  await assert.rejects(h.drive(h.api.nvSearch(adaptiveQuery,h.time+10000)),opts.ignoreModeChange?/MODE_NOT_SELECTED/:/NOT_STARTED/);
 }
});
test('exact-match detail navigation preserves the selected mode and only opens observed record identities',async()=>{
 const h=fixture({rows:manyPublicRows(21),exactRows:observed.slice(0,2),initialPageSize:25});
 await h.drive(h.api.nvSearch(adaptiveQuery,h.time+45000));
 await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},h.time+45000));
 await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},h.time+45000));
 assert.equal(h.mode,'EXACT_MATCH');assert.deepEqual(h.opened,observed.slice(0,2).map(r=>r[1]));assert.equal(h.clicks,2);
});
test('Nevada exact narrowing accepts only the master-approved twenty-record threshold',async()=>{
 for(const exact_above of [0,10,21,'20',null]){
  const h=fixture();await assert.rejects(h.drive(h.api.nvSearch({...adaptiveQuery,exact_above},h.time+45000)),/COMMAND_INVALID/);assert.equal(h.clicks,0);
 }
});

test('Nevada opens a first-page reservation after collecting a 160-row two-page search',async()=>{
 const rows=manyPublicRows(160);rows[0]=['CCA','C20190204-2019','C20190204-2019','','','','Expired'];
 const h=fixture({rows,reservation:true,initialPageSize:25,pageSizeControl:true});
 const search=await h.search();assert.equal(search.total,160);
 const detail=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'C20190204-2019'},h.time+45000));
 assert.equal(detail.fields['Entity Number'],'C20190204-2019');
 assert.deepEqual(h.opened,['C20190204-2019']);assert.equal(h.clicks,1);
});

test('Nevada refuses an earlier-page record whose row changed before detail navigation',async()=>{
 const rows=manyPublicRows(160);rows[0]=['CCA','C20190204-2019','C20190204-2019','','','','Expired'];
 const h=fixture({rows,reservation:true,initialPageSize:100});await h.search();
 rows[0][6]='Active';
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'C20190204-2019'},h.time+45000)),/DETAIL_NOT_OBSERVED/);
 assert.deepEqual(h.opened,[]);
});

test('Nevada coalesces an identical source row repeated across otherwise distinct completed pages',async()=>{
 const rows=manyPublicRows(1322);
 const repeated=['Ronald Johnson','NV20121265330','','NT7 Business License Sole Proprietor','','04/26/2012 09:19 AM','Expired'];
 rows[598]=[...repeated];rows[601]=[...repeated];
 const h=fixture({rows,initialPageSize:100}),r=await h.search();
 assert.equal(r.complete,true);assert.equal(r.total,1321);assert.equal(r.rows.length,1321);
 assert.equal(r.rows.filter(x=>x.identifier==='NV20121265330').length,1);
});

test('Nevada conflicting cross-page duplicates remain incomplete',async()=>{
 for(const field of [0,3,4,5,6]){
  const rows=manyPublicRows(4);rows[2]=[...rows[0]];rows[2][field]+=' changed';
  await assert.rejects(fixture({rows}).search(),/RESULTS_INCOMPLETE/);
 }
});

test('Nevada identical rows within the same page do not silently establish completeness',async()=>{
 const rows=manyPublicRows(4);rows[1]=[...rows[0]];
 await assert.rejects(fixture({rows}).search(),/RESULTS_INCOMPLETE/);
 const later=manyPublicRows(6);later[2]=[...later[0]];later[3]=[...later[0]];
 await assert.rejects(fixture({rows:later}).search(),/RESULTS_INCOMPLETE/);
});

test('Nevada larger public page recovers a 38-result search whose 25-row final page omits two rows',async()=>{
 const rows=manyPublicRows(38);
 await assert.rejects(fixture({rows,initialPageSize:25,pagingMissing:2}).search(),/PAGINATION_INCOMPLETE/);
 const h=fixture({rows,initialPageSize:25,pagingMissing:2,pageSizeControl:true}),r=await h.search();
 assert.equal(r.total,38);assert.equal(r.rows.length,38);assert.equal(h.pageSize,50);assert.equal(h.resizeClicks,1);assert.equal(h.clicks,1);
 assert.equal(new Set(r.rows.map(x=>x.identifier)).size,38);
});

test('Nevada 100-row control retains complete bounded pagination for larger lists',async()=>{
 const h=fixture({rows:manyPublicRows(138),initialPageSize:25,pageSizeControl:true}),r=await h.search();
 assert.equal(r.total,138);assert.equal(h.pageSize,100);assert.equal(h.resizeClicks,1);
});

for(const count of [501,1322,5463,10000])test(`Nevada completes all ${count} rows without truncating a broad reviewed name`,async()=>{
 const h=fixture({rows:manyPublicRows(count),initialPageSize:25,pageSizeControl:true}),r=await h.search();
 assert.equal(r.total,count);assert.equal(r.rows.length,count);assert.equal(new Set(r.rows.map(x=>x.identifier)).size,count);
 assert.equal(h.pageSize,100);assert.equal(h.clicks,1);assert.ok(h.time<=46000);
});

test('Nevada completes a 5463-row alias with background timer clamping inside its bounded allowance',async()=>{
 const h=fixture({rows:manyPublicRows(5463),initialPageSize:25,pageSizeControl:true,timerClamp:1000});
 const r=await h.search(75000);
 assert.equal(r.total,5463);assert.equal(r.rows.length,5463);
 assert.equal(new Set(r.rows.map(x=>x.identifier)).size,5463);assert.ok(h.time<=75000);
});

test('Nevada slow large alias can finish within 110 seconds while the old 75-second command ends incomplete',async()=>{
 const options={rows:manyPublicRows(5463),initialPageSize:25,pageSizeControl:true,oldPageDelay:1700};
 await assert.rejects(fixture(options).search(75000),/INCOMPLETE/);
 const h=fixture(options),r=await h.search(110000);
 assert.equal(r.total,5463);assert.equal(r.rows.length,5463);assert.ok(h.time<=111000);
});

test('Nevada large alias gets source-latency margin through the real content command',async()=>{
 const options={rows:manyPublicRows(5463),initialPageSize:25,pageSizeControl:true,oldPageDelay:2300};
 await assert.rejects(fixture(options).search(110000),/INCOMPLETE/);
 const h=fixture(options),r=await h.drive(h.api.handle({action:'registry-nv',
  query:{state:'NV',operation:'search',name:'Example'},budgetMs:150000}));
 assert.equal(r.ok,true);assert.equal(r.evidence.total,5463);assert.equal(r.evidence.rows.length,5463);
 assert.ok(h.time>111000&&h.time<=151000);
 const limited=fixture(options);
 await assert.rejects(limited.drive(limited.api.handle({action:'registry-nv',
  query:{state:'NV',operation:'search',name:'Example'},budgetMs:60000})),/INCOMPLETE/);
 assert.ok(limited.time<=61000);
});
test('Nevada still refuses over-limit, missing, duplicate and slow large result pages',async()=>{
 for(const options of [{rows:manyPublicRows(10001)},{rows:manyPublicRows(1322),truncate:true},
     {rows:manyPublicRows(1322),duplicate:true},{rows:manyPublicRows(1322),oldPageDelay:5000}]){
  const h=fixture({initialPageSize:25,pageSizeControl:true,...options});
  await assert.rejects(h.search(),/INCOMPLETE/);assert.ok(h.time<=46000);
 }
});

test('Nevada never accepts a changed total or unacknowledged page-size selection',async()=>{
 for(const options of [{resizeIgnored:true},{resizeTotalDrift:true}]){
  const h=fixture({rows:manyPublicRows(38),initialPageSize:25,pageSizeControl:true,...options});
  await assert.rejects(h.search(),/INCOMPLETE/);assert.equal(h.resizeClicks,1);assert.equal(h.clicks,1);assert.ok(h.time<=46000);
 }
});

test('Nevada single-page searches do not touch the page-size control',async()=>{
 const h=fixture({rows:observed,initialPageSize:25,pageSizeControl:true}),r=await h.search();
 assert.equal(r.total,4);assert.equal(h.resizeClicks,0);
});

test('Nevada native Return To Search waits for the hydrated public form',async()=>{
 const h=fixture({returnFormDelay:900});h.detail();
 const r=await h.drive(h.api.nvReturnSearch(h.time+45000));
 assert.equal(r.ok,true);assert.equal(h.api.registryDocumentReady(),true);assert.ok(h.time>=1900);assert.equal(h.clicks,0);
 assert.equal(h.returnResultsClicks,1);assert.equal(h.returnSearchClicks,0);
});

test('Nevada reuses the ordinary results form after a slow hydration within its original allowance',async()=>{
 const h=fixture({returnFormDelay:12000});h.detail();
 const r=await h.drive(h.api.nvReturnSearch(h.time+45000));
 assert.equal(r.ok,true);assert.equal(h.time,13000);assert.equal(h.returnResultsClicks,1);assert.equal(h.returnSearchClicks,0);
});

test('Nevada return observes selection-only hydration without waiting for the watchdog',async()=>{
 for(const returnAttribute of ['aria-selected','data-value']){
  const h=fixture({returnFormDelay:900,returnAttribute});h.detail();
  const r=await h.drive(h.api.nvReturnSearch(h.time+10000));
  assert.equal(r.ok,true);assert.equal(h.api.registryDocumentReady(),true);
  assert.equal(h.time,1900);assert.equal(h.clicks,0);
 }
});

test('Nevada readiness diagnostics distinguish a detail route using only public booleans',async()=>{
 const h=fixture();h.detail();
 const result=await h.api.handle({action:'registry-ready'});
 assert.equal(result.ready,false);
 assert.equal(result.nv_readiness.search_route,false);
 assert.equal(result.nv_readiness.inputs_present,false);
 assert.deepEqual(Object.keys(result.nv_readiness).sort(),['business_selected','document_loaded','inputs_present','loader_clear','search_enabled','search_mode_selected','search_route']);
 assert.ok(Object.values(result.nv_readiness).every(value=>typeof value==='boolean'));
});

test('Nevada missing or incomplete native return cannot be accepted as a completed search',async()=>{
 const h=fixture();h.detail();const read=h.context.document.querySelectorAll;
 h.context.document.querySelectorAll=q=>q==='button'?[]:read(q);
 await assert.rejects(h.drive(h.api.nvReturnSearch(h.time+45000)),/RETURN_SEARCH_MISSING/);
 const delayed=fixture({returnFormDelay:46000});delayed.detail();
 await assert.rejects(delayed.drive(delayed.api.nvReturnSearch(delayed.time+45000)),/REGISTRY_NV_RETURN_READY_TIMEOUT/);
});

test('Nevada collects both national records and local chapters without choosing one',async()=>{
 const f=fixture();const r=await f.search();assert.equal(r.total,4);assert.deepEqual(Array.from(r.rows,x=>x.identifier),observed.map(x=>x[1]));
 assert.equal(f.clicks,1);assert.ok(r.rows.every(r=>!('detail_url' in r)&&!('address' in r)));assert.equal(r.verification_pending,false);
});

test('Nevada waits for Search replacement caused by filter input rendering',async()=>{
 const f=fixture({replaceSearchOnInput:true});const result=await f.search();
 assert.equal(result.total,4);assert.equal(f.clicks,1);assert.equal(f.staleClicks,0);
});

test('Nevada unrelated rendering cannot starve a stable current Search button',async()=>{
 const f=fixture({unrelatedMutations:true,replaceSearchOnInput:true});
 const r=await f.search();assert.equal(r.total,4);assert.equal(f.clicks,1);assert.equal(f.staleClicks,0);
});

test('Nevada retries a fresh form once when its first Search never starts a response',async()=>{
 const f=fixture({ignoredSearches:1}),r=await f.search();
 assert.equal(r.total,4);assert.equal(f.clicks,2);assert.ok(f.time<6000);
});

test('Nevada never repeats Search after loading has started, even for a slow response',async()=>{
 const f=fixture({responseDelay:6000}),r=await f.search();
 assert.equal(r.total,4);assert.equal(f.clicks,1);
});

test('Nevada no-activity retry does not extend the command budget or invent a negative',async()=>{
 const f=fixture({activity:false,rows:[]});await assert.rejects(f.search(),/SEARCH_NOT_STARTED/);
 assert.equal(f.clicks,2);assert.ok(f.time<=46000);
});

test('Nevada refuses to retry a Search whose name was changed after submission',async()=>{
 const f=fixture({ignoredSearches:1,changedQueryBeforeRetry:true});
 await assert.rejects(f.search(),/SEARCH_NOT_STARTED/);assert.equal(f.clicks,1);
});

test('Nevada throttled retry cannot execute beyond the original deadline',async()=>{
 const f=fixture({activity:false,timerClamp:60000,rows:[]});
 await assert.rejects(f.search(),/SEARCH_NOT_STARTED/);assert.equal(f.clicks,0);
});

test('Nevada retains observed NR rows without treating them as issued business identities',async()=>{
 const nr=['The Junior Swim League LLC','NR20230725-22746','NR20230725-22746','','','07/25/2023 01:17 PM','Expired'];
 const f=fixture({rows:[observed[1],nr]}),r=await f.search();
 assert.equal(r.total,2);assert.equal(r.rows[1].identifier,nr[1]);assert.equal(r.rows[1].entity_type,'');
 await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:nr[1]},45000)),/DETAIL_FIELDS_INCOMPLETE/);
 for(const changed of [['NO-ID',''],['NR20230725-22746','Foreign Non-Profit Corporation (80)'],['NV123','']]){
  const row=[...nr];row[1]=changed[0];row[3]=changed[1];await assert.rejects(fixture({rows:[row]}).search(),/RESULTS_INCOMPLETE/);
 }
});

test('Nevada dated C rows without an entity type are retained only as unclassified identities',async()=>{
 const row=['MIRROR MAGIC FOTO BOOTH','C20180913-0530','C20180913-0530','','','','Expired'];
 const h=fixture({rows:[observed[1],row]}),r=await h.search();
 assert.equal(r.total,2);assert.equal(r.rows[1].identifier,row[1]);assert.equal(r.rows[1].entity_type,'');
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[1]},45000)),/DETAIL_FIELDS_INCOMPLETE/);
 for(const changed of [[...row.slice(0,2),'C20180914-0530',...row.slice(3)], [...row.slice(0,3),'Foreign Non-Profit Corporation (80)',...row.slice(4)], [...row.slice(0,6),'']])
  await assert.rejects(fixture({rows:[changed]}).search(),/RESULTS_INCOMPLETE/);
});

test('Nevada preserves unsupported blank business ID records for conservative master filtering',async()=>{
 const pending=['Ronald McDonald House Charities of Northeast Indiana','','E38494562024-0','Foreign Non-Profit Corporation (80)','','12/19/2023 12:00 AM','Expired'];
 const f=fixture({rows:[observed[1],pending]}),r=await f.search();
 assert.equal(r.total,2);assert.equal(r.rows[1].identifier,pending[2]);
 assert.equal(r.rows[1].entity_number,pending[2]);assert.equal(r.rows[1].business_identifier_missing,true);
 await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:pending[2]},45000)),/DETAIL_NOT_OBSERVED/);
 assert.equal(f.opened.length,0);
 for(const changes of [{1:'UNKNOWN'},{2:''},{6:''}]){
  const row=[...pending];for(const [i,v] of Object.entries(changes))row[i]=v;
  await assert.rejects(fixture({rows:[row]}).search(),/RESULTS_INCOMPLETE/);
 }
 await assert.rejects(fixture({rows:[pending,pending]}).search(),/RESULTS_INCOMPLETE/);
});

test('Nevada retains an issued row with a visibly blank status without inventing status',async()=>{
 const row=['Something Local, LLC','NV20201884142','E8938352020-2','Domestic Limited Liability Company (86)','','08/26/2020 12:00 AM',''];
 const result=await fixture({rows:[observed[1],row]}).search();
 assert.equal(result.total,2);assert.equal(result.rows[1].raw_status,'');
 assert.equal(result.rows[1].identifier,row[1]);
 for(const changes of [{1:''},{3:''}]){
  const changed=[...row];for(const [i,v] of Object.entries(changes))changed[i]=v;
  await assert.rejects(fixture({rows:[changed]}).search(),/RESULTS_INCOMPLETE/);
 }
});

test('Nevada restores all row identities including a blank-business-ID row between two details',async()=>{
 const pending=['Unrelated charity','','E38494562024-0','Foreign Entities Not Required to Register In Nevada','','12/19/2023 12:00 AM','Expired'];
 const f=fixture({rows:[...observed.slice(0,2),pending]});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);assert.equal(f.opened.length,2);
});
test('initial empty grid cannot establish non-registration without a response',async()=>{const f=fixture({activity:false,rows:[]});await assert.rejects(f.search(),/SEARCH_NOT_STARTED/);});
test('completed empty response is accepted only after observed loading cycle',async()=>{const f=fixture({rows:[]});const r=await f.search();assert.equal(r.total,0);assert.equal(r.complete,true);});
test('truncated pagination cannot become a partial positive or negative',async()=>{const f=fixture({truncate:true});await assert.rejects(f.search(),/PAGINATION_INCOMPLETE/);});
test('pager changing before rows does not repeat the previous page',async()=>{const f=fixture({oldPageDelay:600});const r=await f.search();assert.equal(r.total,4);assert.ok(f.time>=1700);});
test('repeated rows across pages cannot pass as complete results',async()=>{const f=fixture({duplicate:true});await assert.rejects(f.search(),/RESPONSE_INCOMPLETE|RESULTS_INCOMPLETE/);});
test('stalled Nevada responses stop at 75 seconds without restarting the request',async()=>{
 for(const rows of [[],observed]) for(const responseDelay of [80000,120000]) {
  const f=fixture({rows,responseDelay});
  await assert.rejects(f.search(150000),/REGISTRY_NV_SEARCH_RESPONSE_TIMEOUT/);
  assert.equal(f.clicks,1);assert.ok(f.time<=76300);
 }
});

test('Nevada HTTP failures cannot turn a rendered empty grid into Not Registered',async()=>{
 for(const status of [0,403,429,500,503]){
  const h=fixture({rows:[],responseDelay:2000});h.setHttpStatus(status);
  await assert.rejects(h.search(150000),/REGISTRY_NV_SEARCH_SOURCE_ERROR/);
  assert.equal(h.clicks,1);assert.ok(h.time<5000);
 }
});
test('Nevada unsupported Contains cannot issue a request or start a name fallback',async()=>{
 const h=fixture({rows:[],responseDelay:2000});h.setHttpStatus(500);
 await assert.rejects(h.drive(h.api.nvSearch({state:'NV',operation:'search',name:'Casey',search_mode:'CONTAINS'},h.time+150000)),/REGISTRY_COMMAND_INVALID/);
 assert.equal(h.clicks,0);
});
test('Nevada missing HTTP observer cannot certify an empty response',async()=>{
 const h=fixture({rows:[]});delete h.context.window.postMessage;
 await assert.rejects(h.search(),/REGISTRY_NV_HTTP_OBSERVER_UNAVAILABLE/);assert.equal(h.clicks,0);
});
test('healthy Nevada positive and zero responses retain their results below the limit',async()=>{
 for(const rows of [[],observed]) for(const responseDelay of [100,10000,19000]) {
  const f=fixture({rows,responseDelay}); const r=await f.search(150000);
  assert.equal(r.complete,true);assert.equal(r.total,rows.length);assert.equal(f.clicks,1);
 }
});
test('Nevada broad and exact searches retain the original parent deadline',async()=>{
 const query={state:'NV',operation:'search',name:'ELI',exact_above:20};
 const f=fixture({rows:manyPublicRows(25),exactRows:[],responseDelay:10000});
 const r=await f.drive(f.api.nvSearch(query,f.time+60000));assert.equal(r.total,0);assert.equal(r.search_mode,'EXACT_MATCH');assert.equal(f.clicks,2);
 const bounded=fixture({rows:manyPublicRows(25),exactRows:[],responseDelay:10000});
 await assert.rejects(bounded.drive(bounded.api.nvSearch(query,bounded.time+15000)),/SEARCH_RESPONSE_TIMEOUT/);
 assert.equal(bounded.clicks,2);assert.ok(bounded.time<=16000);
});

test('three original native large first pages reach approved exact narrowing without enumerating the broad set',async()=>{
 const cases=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/nv-native-large-first-page-20261223.json'),'utf8')).cases;
 const before=expose(require('node:child_process').execFileSync('git',['show','99a61b1:deployment/staging_connector/registry-content.js'],{encoding:'utf8'}));
 const cells=r=>[r.entityName,r.nvBusinessId,r.entityNo,r.entityType,r.registeredAgentName,r.creationDate,r.status];
 assert.equal(new Set(cases.map(c=>c.organization.ein)).size,3);
 for(const c of cases){
  const options={rows:c.broad.items.map(cells),nativeBroadTotal:c.broad.totalItemCount,exactRows:c.exact.items.map(cells),initialPageSize:c.broad.pageSize};
  const old=fixture({...options,script:before});
  await assert.rejects(old.drive(old.api.nvSearch({state:'NV',operation:'search',name:c.query,exact_above:20},old.time+150000)),/PAGINATION_INCOMPLETE/);
  assert.equal(old.clicks,1);
  const h=fixture(options),result=await h.drive(h.api.nvSearch({state:'NV',operation:'search',name:c.query,exact_above:20},h.time+150000));
  assert.equal(result.total,c.exact.totalItemCount);assert.equal(result.broad_total,c.broad.totalItemCount);assert.equal(result.search_mode,'EXACT_MATCH');
  assert.deepEqual(Array.from(result.rows,r=>r.identifier),c.exact.items.map(r=>r.nvBusinessId));
  assert.equal(h.clicks,2);assert.equal(h.pagingClicks,0);assert.ok(h.time<3000);
 }
});

test('slow Nevada responses stop within twenty seconds and cannot manufacture a completed negative',async()=>{
 for(const responseDelay of [21000,30000,54000,65000]){
  const h=fixture({rows:[],responseDelay});await assert.rejects(h.search(150000),/SEARCH_RESPONSE_TIMEOUT/);
  assert.equal(h.clicks,1);assert.ok(h.time<=22000);
 }
 const c=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/nv-native-large-first-page-20261223.json'),'utf8')).cases[0];
 const h=fixture({rows:c.broad.items.map(r=>[r.entityName,r.nvBusinessId,r.entityNo,r.entityType,r.registeredAgentName,r.creationDate,r.status]),nativeBroadTotal:c.broad.totalItemCount,initialPageSize:25});
 await assert.rejects(h.search(),/PAGINATION_INCOMPLETE/);assert.equal(h.clicks,1);assert.equal(h.pagingClicks,0);
});

test('zero-result response observed only after timer throttling is not invented',async()=>{const f=fixture({activity:false,timerClamp:60000,rows:[]});await assert.rejects(f.search(),/SEARCH_NOT_STARTED/);});
test('wrong column schema is incomplete',async()=>{const f=fixture();const prior=f.grid.querySelectorAll;f.grid.querySelectorAll=q=>q==='[role="columnheader"]'?[]:prior(q);await assert.rejects(f.search(),/COLUMNS_CHANGED/);});
test('Nevada extracts corporation fields and stops before registered-agent duplicates',()=>{const f=fixture();const fields=f.detail();assert.equal(fields['NV Business ID'],'NV20121738342');assert.equal(fields['Entity Status'],'Active');assert.equal(fields['Annual Renewal Due Date/Expiration Date'],'12/31/2026');assert.ok(!('Street Address' in fields));});
test('wrong detail business ID cannot be accepted',()=>{assert.equal(fixture({detailId:'NV19931054903'}).detail(),null);});
test('unobserved business ID cannot trigger a guessed navigation',async()=>{const f=fixture();await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:'NV999'},45000)),/NOT_OBSERVED/);assert.equal(f.opened.length,0);});
test('Nevada waits for a delayed complete filing grid after entity fields load',async()=>{
 const h=fixture(),read=h.context.document.querySelectorAll;let gridReady=false;
 const filingHeaders=['Filed Date','Effective Date','Filing Number','Filing Type','Source','No. of Pages'];
 const cells=['06/18/2025','06/18/2025','20254979739','Charitable Solicitation Registration Statement','Email','5'];
 const grid={getAttribute:()=> '2',querySelector:()=>null,querySelectorAll:q=>q==='[role="columnheader"]'
  ?filingHeaders.map(label=>({getAttribute:()=>label})):q==='tbody > tr[role="row"]'
  ?[{querySelector:()=>({}),querySelectorAll:()=>cells.map(innerText=>({innerText,querySelector:()=>null}))}]:[]};
 const table={querySelectorAll:q=>q==='h4'?[{innerText:'Filing History Details'}]:q==='[role="columnheader"]'?grid.querySelectorAll(q):[],querySelector:q=>q==='[role="grid"]'?grid:
  q==='kendo-datapager'?{getAttribute:()=> 'Page 1 of 1'}:q==='kendo-datapager-info'?{innerText:'1 - 1 of 1 items'}:null};
 h.context.document.querySelectorAll=q=>q==='casex-data-table'&&h.context.location.hash.includes('Manage-Business')
  ?gridReady?[table]:[]:read(q);
 await h.search();
 // The real render mutates the DOM. Feed that observation through the normal
 // fixture's scheduled detail mutation, rather than exposing application state.
 const Observer=h.context.MutationObserver;let notify;
 h.context.MutationObserver=class extends Observer {constructor(fn){super(fn);notify=fn;}};
 h.context.setTimeout(()=>{gridReady=true;notify?.([{target:h.context.document.documentElement,addedNodes:[],removedNodes:[]}]);},12000);
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,true);assert.equal(result.filings.total,1);
 assert.equal(result.filings.rows[0][3],'Charitable Solicitation Registration Statement');
});

function filingHistoryFixture({stale=false,placeholder=false,empty=false,spinner=true,hydrateEmptyAfter=null,unlabelled=false}={}) {
 const h=fixture({rows:[observed[1]]}),read=h.context.document.querySelectorAll;
 let emptyNow=empty,spinnerNow=spinner,hydrationStarted=false,notify;
 const Observer=h.context.MutationObserver;
 h.context.MutationObserver=class extends Observer {constructor(fn){super(fn);notify=fn;}};
 const headers=['Filed Date','Effective Date','Filing Number','Filing Type','Source','No. of Pages'];
 const cells=['04/03/2026','04/03/2026','20265650484',unlabelled?'':'Charitable Solicitation Registration Statement','Mail','3'];
 const row={querySelector:()=>({}),querySelectorAll:()=>cells.map(innerText=>({innerText:placeholder?'':innerText,querySelector:()=>null}))};
 const grid={getAttribute:()=>emptyNow?'1':'2',querySelector:q=>q==='.k-grid-norecords'&&emptyNow?{}:null,
  querySelectorAll:q=>q==='[role="columnheader"]'?headers.map(label=>({getAttribute:()=>label})):
   q==='tbody > tr[role="row"]'?emptyNow?[]:[row]:[]};
 const table={querySelectorAll:q=>q==='h4'?[{innerText:'Filing History Details'}]:q==='[role="columnheader"]'?grid.querySelectorAll(q):[],querySelector:q=>q==='[role="grid"]'?grid:
  q==='kendo-datapager'&&!emptyNow?{getAttribute:()=> 'Page 1 of 1'}:
  q==='kendo-datapager-info'&&!emptyNow?{innerText:'1 - 1 of 1 items'}:null};
 h.context.document.querySelectorAll=q=>{
  const detail=h.context.location.hash.includes('Manage-Business');
  if(detail&&q==='casex-data-table'&&hydrateEmptyAfter!==null&&!hydrationStarted){
   hydrationStarted=true;h.context.setTimeout(()=>{emptyNow=false;spinnerNow=false;
    notify?.([{target:{nodeType:1,closest:()=>({})},addedNodes:[],removedNodes:[]}]);},hydrateEmptyAfter);
  }
  if(q==='casex-data-table')return detail?[table]:stale?[...read(q),table]:read(q);
  if(q==='.app-loader-pane .circle-loader'&&detail)return spinnerNow?[{getClientRects:()=>[{}]}]:[];
  return read(q);
 };
 return h;
}
test('Nevada keeps a fully identified unlabelled legacy filing without inventing its type',async()=>{
 const h=filingHistoryFixture({unlabelled:true});await h.search();const start=h.time;
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,true);assert.equal(result.filings.rows[0][3],'');
 assert.equal(result.filings.rows[0][2],'20265650484');assert.ok(h.time-start<3000);
});

test('Nevada accepts a newly mounted complete filing history despite an unrelated global spinner',async()=>{
 const h=filingHistoryFixture();await h.search();const start=h.time;
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,true);assert.equal(result.filings.rows[0][2],'20265650484');
 assert.ok(h.time-start<1000,'complete evidence is read without waiting for unrelated detail requests');
});
test('Nevada cannot reuse a previous entity filing table even when its contents look complete',async()=>{
 const h=filingHistoryFixture({stale:true,spinner:false});await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,false);assert.equal(result.filings.failure_code,'REGISTRY_NV_FILINGS_NOT_REFRESHED');
});
test('Nevada global-spinner optimization does not accept filing placeholders',async()=>{
 const h=filingHistoryFixture({placeholder:true});await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,false);assert.equal(result.filings.failure_code,'REGISTRY_NV_FILINGS_INCOMPLETE');
});
test('Nevada accepts a freshly mounted settled empty filing history but never a stale empty grid',async()=>{
 for(const stale of [false,true]){
  const h=filingHistoryFixture({empty:true,stale,spinner:false});await h.search();
  const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
  assert.equal(result.filings.complete,!stale);
  if(!stale)assert.equal(result.filings.total,0);
 }
});

test('Nevada loading empty filing placeholder waits for its actual charity filing',async()=>{
 const h=filingHistoryFixture({empty:true,spinner:true,hydrateEmptyAfter:800});await h.search();const start=h.time;
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,true);assert.equal(result.filings.total,1);
 assert.equal(result.filings.rows[0][3],'Charitable Solicitation Registration Statement');
 assert.ok(h.time-start>=800);assert.ok(h.time-start<2000);
});

test('Nevada never treats a loading empty filing grid as completed absence',async()=>{
 const h=filingHistoryFixture({empty:true,spinner:true});await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},h.time+45000));
 assert.equal(result.filings.complete,false);assert.equal(result.filings.failure_code,'REGISTRY_NV_FILINGS_RESPONSE_PENDING');
});

test('Nevada filing pagination waits for old rows to be replaced after the pager advances',async()=>{
 const h=fixture(),headers=['Filed Date','Effective Date','Filing Number','Filing Type','Source','No. of Pages'];
 const filing=id=>['06/02/2026','06/02/2026',String(id),'Charitable Solicitation Registration Statement','Online','1'];
 let page=1,rows=[filing(1),filing(2)],notify;
 const grid={querySelector:()=>null,querySelectorAll:q=>q==='[role="columnheader"]'
  ?headers.map(label=>({getAttribute:()=>label})):q==='tbody > tr[role="row"]'
  ?rows.map(cells=>({querySelector:()=>({}),querySelectorAll:()=>cells.map(innerText=>({innerText,querySelector:()=>null}))})):[]};
 const target={nodeType:1,closest:()=>({})};
 const table={querySelectorAll:()=>[{innerText:'Filing History Details'}],querySelector:q=>q==='[role="grid"]'?grid:
  q==='kendo-datapager'?{getAttribute:()=>`Page ${page} of 2`}:q==='kendo-datapager-info'
  ?{innerText:page===1?'1 - 2 of 4 items':'3 - 4 of 4 items'}:q==='button[aria-label="Go to the next page"]'
  ?{disabled:false,getAttribute:()=>null,click:()=>{
    page=2;rows=[filing(3),filing(2)];
    notify?.([{target,addedNodes:[],removedNodes:[]}]);
    h.context.setTimeout(()=>{rows=[filing(3),filing(4)];notify?.([{target,addedNodes:[],removedNodes:[]}]);},800);
  }}:null};
 h.context.document.querySelectorAll=q=>q==='casex-data-table'?[table]:q==='.app-loader-pane .circle-loader'?[]:[];
 const Observer=h.context.MutationObserver;
 h.context.MutationObserver=class extends Observer {constructor(fn){super(fn);notify=fn;}};
 const collected=await h.drive(h.api.nvPages('Filing History Details',headers,h.time+45000));
 assert.deepEqual(Array.from(collected,row=>row.cells[2]),['1','2','3','4']);
 assert.ok(h.time>=1800,'the old filing row is not accepted with the new pager');
});

test('Nevada public larger filing view avoids ten-row boundary overlap without relaxing totals',async()=>{
 const h=fixture(),headers=['Filed Date','Effective Date','Filing Number','Filing Type','Source','No. of Pages'];
 const filings=Array.from({length:30},(_,i)=>['04/01/2022','04/01/2022',String(20222264500+i),'Charitable Solicitation Registration Statement','Email','']);
 let size=10,menu=false,values=filings.slice(0,10),notify,clicks=0;
 const Observer=h.context.MutationObserver;
 h.context.MutationObserver=class extends Observer{constructor(fn){super(fn);notify=fn;}};
 const combo={getClientRects:()=>[{}],getAttribute:k=>k==='aria-controls'?'filing-sizes':null,
  querySelector:()=>({innerText:String(size)}),click:()=>{menu=true;}};
 const option={innerText:'50',getClientRects:()=>[{}],click:()=>{
  clicks++;menu=false;size=50;
  h.context.setTimeout(()=>{values=filings;notify?.([{target:{nodeType:1,closest:()=>({})},addedNodes:[],removedNodes:[]}]);},800);
 }};
 const grid={querySelector:()=>null,querySelectorAll:q=>q==='[role="columnheader"]'?headers.map(label=>({getAttribute:()=>label})):
  q==='tbody > tr[role="row"]'?values.map(cells=>({querySelector:()=>({}),querySelectorAll:()=>cells.map(innerText=>({innerText,querySelector:()=>null}))})):[]};
 const table={querySelectorAll:()=>[{innerText:'Filing History Details'}],querySelector:q=>q==='[role="grid"]'?grid:
  q==='kendo-datapager'?{getAttribute:()=>`Page 1 of ${Math.ceil(30/size)}`}:
  q==='kendo-datapager-info'?{innerText:`1 - ${values.length} of 30 items`}:
  q==='kendo-datapager [role="combobox"][aria-label="items per page"]'?combo:null};
 const read=h.context.document.querySelectorAll,get=h.context.document.getElementById;
 h.context.document.querySelectorAll=q=>q==='casex-data-table'?[table]:read(q);
 h.context.document.getElementById=id=>id==='filing-sizes'?{getClientRects:()=>menu?[{}]:[],getAttribute:()=> 'listbox',querySelectorAll:()=>[option]}:get(id);
 const start=h.time,first=h.api.nvPage('Filing History Details',headers);
 const expanded=await h.drive(h.api.nvExpandSearchPage(first,h.time+45000,'Filing History Details',headers));
 assert.equal(expanded.values.length,30);assert.equal(expanded.total,30);assert.equal(expanded.page,1);assert.equal(expanded.pages,1);
 assert.equal(clicks,1);assert.ok(h.time-start<3000,'same deadline, no history retry wait');
 assert.equal(new Set(expanded.values.map(c=>c[2])).size,30);
 const collected=await h.drive(h.api.nvPages('Filing History Details',headers,h.time+45000,expanded));
 assert.equal(collected.length,30);assert.equal(collected[9].cells[2],'20222264509');
});

test('Nevada filing placeholders never count as a completed filing page',()=>{
 const h=fixture(),headers=['Filed Date','Effective Date','Filing Number','Filing Type','Source','No. of Pages'];
 const grid={querySelectorAll:q=>q==='[role="columnheader"]'?headers.map(label=>({getAttribute:()=>label})):
  q==='tbody > tr[role="row"]'?[{querySelector:()=>({}),querySelectorAll:()=>headers.map(()=>({innerText:'',querySelector:()=>null}))}]:[]};
 const table={querySelectorAll:()=>[{innerText:'Filing History Details'}],querySelector:q=>q==='[role="grid"]'?grid:
  q==='kendo-datapager'?{getAttribute:()=> 'Page 1 of 1'}:q==='kendo-datapager-info'?{innerText:'1 - 1 of 1 items'}:null};
 h.context.document.querySelectorAll=()=>[table];
 assert.throws(()=>h.api.nvPage('Filing History Details',headers),/FILINGS_INCOMPLETE/);
});

test('detail opens the requested business ID after returning to its result page',async()=>{
 const f=fixture();await f.search();const r=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},45000));
 assert.deepEqual(f.opened,['NV20121738342']);assert.equal(r.fields['Entity Status'],'Active');assert.equal(r.complete,true);
 assert.equal(r.filings.complete,false,'optional unavailable history leaves core detail intact');
});
test('opened detail with a different business ID never returns completed evidence',async()=>{
 const f=fixture({detailId:'NV999'});await f.search();await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:'NV20121738342'},45000)),/DETAIL_FIELDS_INCOMPLETE/);
});

test('Nevada waits for search type after returning from one matching detail to another',async()=>{
 const f=fixture({rows:observed.slice(0,2)});await f.search();
 const old=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 assert.equal(old.fields['Entity Status'],'Permanently Revoked');const started=f.time;
 const current=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000));
 assert.equal(current.fields['NV Business ID'],observed[1][1]);assert.equal(current.fields['Entity Status'],'Active');
 assert.equal(f.clicks,1);assert.ok(f.time-started>=600);assert.deepEqual(f.opened,[observed[0][1],observed[1][1]]);
});

test('Nevada reuses a verified restored result set without requiring another loading cycle',async()=>{
 const f=fixture({rows:observed.slice(0,2),repeatSearchActivity:false});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);assert.equal(f.clicks,1);
});

test('Nevada restores all pages and locates the second identity after returning from a detail',async()=>{
 const f=fixture({repeatSearchActivity:false});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);assert.equal(f.clicks,1);
 assert.deepEqual(f.opened,[observed[0][1],observed[1][1]]);
});

test('Nevada source duplicates remain safely coalesced when returning between two details',async()=>{
 const rows=[...observed.map(r=>[...r]),[...observed[0]],[...observed[1]]];
 const f=fixture({rows,repeatSearchActivity:false});const search=await f.search();
 assert.equal(search.total,4);
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);assert.equal(f.clicks,1);
 assert.deepEqual(f.opened,[observed[0][1],observed[1][1]]);
});

test('Nevada waits for restored rows after the form is ready without issuing a new search',async()=>{
 const f=fixture({rows:observed.slice(0,2),returnGridDelay:1200,repeatSearchActivity:false});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const started=f.time,result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);assert.ok(f.time-started>=1200);assert.equal(f.clicks,1);
});

test('Nevada refuses a restored result list for a changed search name',async()=>{
 const f=fixture({rows:observed.slice(0,2),returnName:'OTHER ORGANIZATION'});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000)),/RESTORED_QUERY_CHANGED/);
 assert.equal(f.clicks,1);assert.deepEqual(f.opened,[observed[0][1]]);
});

test('Nevada refuses changed identities or statuses in the restored result list',async()=>{
 for(const column of [0,1,3,6]) {
  const replacement=observed.slice(0,2).map(r=>[...r]);replacement[1][column]='CHANGED';
  const f=fixture({rows:observed.slice(0,2),returnRows:replacement});await f.search();
  await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
  await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000)),/RESTORED_RESULTS_CHANGED/);
  assert.equal(f.clicks,1);assert.deepEqual(f.opened,[observed[0][1]]);
 }
});

test('Nevada does not search a partially mounted return form beyond its command budget',async()=>{
 const f=fixture({rows:observed.slice(0,2),returnFormDelay:60000});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},f.time+1000)),/RESPONSE_INCOMPLETE/);
 assert.equal(f.clicks,1);
});
test('extra search filters are refused rather than narrowing the search invisibly',async()=>{const f=fixture();await assert.rejects(f.drive(f.api.nvSearch({state:'NV',operation:'search',name:'MAKE-A-WISH',status:'Active'},45000)),/COMMAND_INVALID/);assert.equal(f.clicks,0);});
test('Nevada collector uses the approved public ORION connector scope',()=>{
 const folder=process.env.CC_TEST_TRIAL_DIR||path.join(__dirname,'../deployment/staging_connector');
 const m=JSON.parse(fs.readFileSync(path.join(folder,'manifest.json'),'utf8'));
 assert.ok(m.host_permissions.includes('https://orion.nv.gov/portal/public/*'));
 assert.ok(m.content_scripts.some(entry=>entry.matches.includes('https://orion.nv.gov/portal/public/*')&&entry.js.includes('registry-content.js')));
});

test('NV streams click and filing checkpoints with real frontend command IDs without altering results',async()=>{
 const h=fixture({rows:observed.slice(0,2)}),messages=[];
 const sendPulse=h.context.chrome.runtime.sendMessage; h.context.chrome.runtime.sendMessage=async m=>{if(m.action==='nv-input-settle')return sendPulse(m);messages.push(JSON.parse(JSON.stringify(m)));};
 const diagnosticId='abcdef0123456789abcdef0123456789';
 const result=await h.drive(h.api.handle({action:'registry-nv',diagnosticId,query:{state:'NV',operation:'search',name:'MAKE-A-WISH'},budgetMs:45000}));
 assert.equal(result.ok,true);assert.ok(messages.some(m=>m.nv_diagnostic.phase==='search-returned'));
 const detail=await h.drive(h.api.handle({action:'registry-nv',diagnosticId,query:{state:'NV',operation:'detail',identifier:observed[0][1]},budgetMs:45000}));
 assert.equal(detail.ok,true);assert.ok(messages.some(m=>m.nv_diagnostic.phase==='detail-clicked'));
 assert.ok(messages.some(m=>m.nv_diagnostic.phase==='filings-started'));
 assert.ok(messages.some(m=>m.nv_diagnostic.phase==='filings-incomplete'));
 assert.equal(detail.evidence.filings.complete,false,'fixture has no filing table');
 assert.ok(messages.every(m=>m.id===diagnosticId&&!('name' in m.nv_diagnostic)&&!('identifier' in m.nv_diagnostic)));
});


test('NV trial blank detail type reads bound history within the original deadline',async()=>{
 for(const type of ['', '-']) {
  const h=filingHistoryFixture();h.fieldValues['Entity Type']=type;
  await h.search();const started=h.time,deadline=h.time+45000;
  const detail=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},deadline,{skipHistory:true}));
  assert.equal(detail.fields['Entity Type'],type);assert.equal(detail.filings.complete,true);
  assert.equal(detail.filings.identifier,observed[1][1]);
  assert.equal(detail.filings.rows[0][3],'Charitable Solicitation Registration Statement');
  assert.ok(h.time-started<1000);assert.ok(h.time<deadline);
 }
});

test('NV trial blank detail type cannot reuse a stale filing table',async()=>{
 const h=filingHistoryFixture({stale:true});h.fieldValues['Entity Type']='-';
 await h.search();const deadline=h.time+45000;
 const detail=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},deadline,{skipHistory:true}));
 assert.equal(detail.filings.complete,false);assert.equal(detail.filings.failure_code,'REGISTRY_NV_FILINGS_NOT_REFRESHED');
 assert.ok(h.time<=deadline);
});

test('NV trial detail completes without a filing table or history wait',async()=>{
 const h=fixture({rows:observed.slice(0,2)}),messages=[];
 const sendPulse=h.context.chrome.runtime.sendMessage; h.context.chrome.runtime.sendMessage=async m=>m.action==='nv-input-settle'?sendPulse(m):messages.push(m);
 const diagnosticId='abcdef0123456789abcdef0123456789';
 await h.drive(h.api.handle({action:'registry-nv',diagnosticId,query:{state:'NV',operation:'search',name:'MAKE-A-WISH'},budgetMs:45000}));
 const started=h.time;
 const detail=await h.drive(h.api.handle({action:'registry-nv',diagnosticId,skipHistory:true,query:{state:'NV',operation:'detail',identifier:observed[1][1]},budgetMs:45000}));
 assert.equal(detail.ok,true);assert.equal(detail.evidence.fields['NV Business ID'],observed[1][1]);
 assert.ok(!('filings' in detail.evidence));assert.ok(h.time-started<35000);
 assert.ok(!messages.some(m=>m.nv_diagnostic.phase.startsWith('filings-')));
});

test('NV trial history omission does not allow an unobserved business ID',async()=>{
 const h=fixture({rows:observed.slice(0,2)});await h.search();
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'NV99999999999'},45000,{skipHistory:true})),/DETAIL_NOT_OBSERVED/);
 assert.equal(h.detailClicks,0);
});

const entityNumberFixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/nv-entity-number-exemption.json'),'utf8'));
const untypedNumberFixture=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/nv-untyped-entity-number-20261015.json'),'utf8'));
test('NV untyped entity-number row opens only its observed supported detail and still requires history',async()=>{
 for(const name of [untypedNumberFixture.fields['Entity Name'],'Independent Community Education Foundation']){
  const row=[...untypedNumberFixture.search_rows[0]];row[0]=name;
  const h=fixture({rows:[row]});Object.assign(h.fieldValues,untypedNumberFixture.fields,{'Entity Name':name});
  const search=await h.search();assert.equal(search.rows[0].identifier,row[2]);assert.equal(search.rows[0].entity_type,'');assert.equal(search.rows[0].business_identifier_missing,true);
  const detail=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[2]},h.time+5000,{skipHistory:true}));
  assert.equal(detail.fields['Entity Number'],row[2]);assert.equal(detail.fields['Entity Type'],'Charitable Solicitation Registration Statement');
  assert.equal(detail.filings.complete,false,'trial skipHistory cannot waive entity-number filing evidence');assert.equal(h.detailClicks,1);
 }
});
test('NV untyped entity-number detail refuses substituted number and corporate category',async()=>{
 for(const changes of [{'Entity Number':'E76543212026-2'},{'Entity Type':'Registered Agent'},{'Entity Type':'Domestic Limited Liability Company (86)'},{'Entity Type':''}]){
  const row=[...untypedNumberFixture.search_rows[0]],h=fixture({rows:[row]});Object.assign(h.fieldValues,untypedNumberFixture.fields,changes);await h.search();
  await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[2]},h.time+5000)),/DETAIL_FIELDS_INCOMPLETE/);
 }
});
test('NV untyped entity-number row without loaded status remains incomplete',async()=>{
 const row=[...untypedNumberFixture.search_rows[0]];row[6]='';const h=fixture({rows:[row]});await assert.rejects(h.search(),/RESULTS_INCOMPLETE/);
});
function entityNumberHarness(changes={}) {
 const fields={...entityNumberFixture.fields,...changes};
 const row=[fields['Entity Name'],'',entityNumberFixture.fields['Entity Number'],
   entityNumberFixture.fields['Entity Type'],'','02/20/2026','Registered'];
 const h=fixture({rows:[row]});Object.assign(h.fieldValues,fields);
 return {h,row,fields};
}
test('NV opens the observed entity number with blank business ID and retains required history collection',async()=>{
 const {h,row}=entityNumberHarness();await h.search();
 const result=await h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[2]},h.time+5000,{skipHistory:true}));
 assert.equal(result.complete,true);assert.equal(result.fields['Entity Number'],row[2]);
 assert.equal(result.filings.complete,false,'missing history remains explicit despite trial skipHistory');
 assert.equal(h.detailClicks,1);
});
test('NV entity-number detail refuses changed number, populated business ID and unrelated type',async()=>{
 for(const changes of [{'Entity Number':'E76543212026-2'}, {'Entity Type':'Registered Agent'}]) {
  const {h,row}=entityNumberHarness(changes);await h.search();
  await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:row[2]},h.time+5000)),/DETAIL_FIELDS_INCOMPLETE/);
 }
 const {h,row}=entityNumberHarness();await h.search();
 h.detail();h.fieldValues['NV Business ID']='NV20261234567';
 assert.equal(h.api.nvFields(row[2]),null);
});
test('NV entity-number detail cannot open an unobserved number or an unsupported category',async()=>{
 const {h,row}=entityNumberHarness();await h.search();
 await assert.rejects(h.drive(h.api.nvDetail({state:'NV',operation:'detail',identifier:'E76543212026-2'},h.time+5000)),/DETAIL_NOT_OBSERVED/);
 const adverse=fixture({rows:[[row[0],'',row[2],'Foreign Non-Profit Corporation (80)','','02/20/2026','Active']]});await adverse.search();
 await assert.rejects(adverse.drive(adverse.api.nvDetail({state:'NV',operation:'detail',identifier:row[2]},adverse.time+5000)),/DETAIL_NOT_OBSERVED/);
 assert.equal(adverse.detailClicks,0);
});


test('Nevada reuses the original list after a brief blank screen on return',async()=>{
 const f=fixture({rows:observed.slice(0,2),resetOnReturn:true,transientBlankMs:1100});await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const returnDiagnostic={replay_clicks:0};
 const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000,{returnDiagnostic}));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);
 assert.equal(f.clicks,1);
 assert.deepEqual(returnDiagnostic,{replay_clicks:0,result:'restored'});
});

test('Nevada reset reopens only the observed business ID after a slow remount',async()=>{
 const f=fixture({rows:manyPublicRows(21),exactRows:observed.slice(0,2),resetOnReturn:true,replayButtonDelay:3300});
 await f.drive(f.api.nvSearch(adaptiveQuery,f.time+45000));
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 const returnDiagnostic={replay_clicks:0};
 const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000,{returnDiagnostic}));
 assert.equal(result.fields['NV Business ID'],observed[1][1]);
 assert.deepEqual(f.submitted.slice(-1),[{id:observed[1][1],name:'',mode:'STARTS_WITH'}]);
 assert.equal(f.clicks,3);
 assert.deepEqual(returnDiagnostic,{replay_clicks:1,result:'reopened_by_id',request_started:true,http_status:200});
});

test('Nevada does not submit an unsettled reset or repeat a failed reset replay',async()=>{
 for(const blocked of [true,false]) {
  const f=fixture({rows:observed.slice(0,2),resetOnReturn:true,replayButtonDelay:blocked?5500:0});
  await f.search();
  await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
  f.setHttpStatus(429);
  const returnDiagnostic={replay_clicks:0};
  await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000,{returnDiagnostic})),
   blocked?/FORM_NOT_SETTLED/:/SEARCH_SOURCE_ERROR/);
  assert.equal(f.clicks,blocked?1:2);
  assert.deepEqual(f.opened,[observed[0][1]]);
  assert.deepEqual(returnDiagnostic,blocked?{result:'lookup_by_id',replay_clicks:0}:
   {result:'lookup_by_id',replay_clicks:1,request_started:true,http_status:429});
 }
});


test('Nevada refuses a business ID result whose observed row changed',async()=>{
 const changed=[...observed[1]];changed[6]='Revoked';
 const f=fixture({rows:observed.slice(0,2),resetOnReturn:true,idResult:[changed]});
 await f.search();
 await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[0][1]},45000));
 await assert.rejects(f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:observed[1][1]},45000)),/RESTORED_RESULTS_CHANGED/);
 assert.equal(f.clicks,2);
 assert.deepEqual(f.opened,[observed[0][1]]);
});

test('Nevada retains the original shortlist after opening a candidate by business ID',async()=>{
 const rows=manyPublicRows(3), f=fixture({rows,resetOnReturn:true,initialPageSize:25});
 await f.search();
 for(const row of rows) {
  const result=await f.drive(f.api.nvDetail({state:'NV',operation:'detail',identifier:row[1]},f.time+45000,{skipHistory:true}));
  assert.equal(result.fields['NV Business ID'],row[1]);
 }
 assert.deepEqual(f.opened,rows.map(row=>row[1]));
 assert.deepEqual(f.submitted.slice(1).map(search=>search.id),rows.slice(1).map(row=>row[1]));
});

// A hidden tab can defer a timer while public DOM mutations still arrive.
test('Nevada accepts an observed selected mode without waiting for a throttled settle timer',async()=>{
 const h=fixture({timerClamp:60000,unrelatedMutations:true});
 await h.drive(h.api.nvSelectSearchMode('EXACT_MATCH',h.time+10000));
 assert.equal(h.mode,'EXACT_MATCH');assert.equal(h.modeClicks,1);assert.equal(h.clicks,0);
 assert.ok(h.time<4000,'mode selection must not consume a delayed minute timer');
});
test('Nevada still rejects an ignored mode change without submitting a search',async()=>{
 const h=fixture({ignoreModeChange:true});
 await assert.rejects(h.drive(h.api.nvSelectSearchMode('EXACT_MATCH',h.time+10000)),/MODE_NOT_SELECTED/);
 assert.equal(h.clicks,0);assert.equal(h.mode,'STARTS_WITH');
});

test('Nevada input guard retains 200ms stability using the worker clock in a throttled tab',async()=>{
 const h=fixture({timerClamp:60000});h.api.setNvDiagnosticId('abcdefghijklmnop');let button={};
 const began=h.time;
 const result=await h.drive(h.api.wait(()=>button,3000,{settle:200,settlePulse:h.api.nvInputSettle,sameCandidate:(a,b)=>a===b}));
 assert.equal(result,button);assert.equal(h.time-began,200);
});
test('Nevada worker-clock input guard rejects a changed candidate',async()=>{
 const h=fixture({timerClamp:60000});h.api.setNvDiagnosticId('abcdefghijklmnop');let reads=0;
 await assert.rejects(h.drive(h.api.wait(()=>++reads===1?{}:null,3000,{settle:200,settlePulse:h.api.nvInputSettle,sameCandidate:(a,b)=>a===b})),/RESPONSE_INCOMPLETE/);
});

test('consecutive organizations in the same Nevada document require separate searches and evidence',async()=>{
 const roster=process.env.CC_OK_TEST_ROSTER ? JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')) : [{name:'First'},{name:'Second'}];
 const h=fixture({rows:[]});
 for(const [index,org] of roster.entries()){
  const query={name:org.name,state:'NV',operation:'search'};
  if(index){
   const reset=await h.drive(h.api.handle({action:'registry-nv-next-search',document:'fixture',deadline:h.time+3500}));
   assert.equal(reset.ok,true);
  }
  const rows=index%2 ? [] : [[...observed[0]]];
  if(rows.length)rows[0][0]=org.name;
  h.nextRows(rows);
  const result=await h.drive(h.api.nvSearch(query,h.time+45000));
  assert.equal(result.total,rows.length);
  if(rows.length)assert.equal(result.rows[0].name,org.name);
  assert.equal(result.query.name,org.name);
  assert.equal(h.clicks,index+1);
 }
 const wrong=await h.api.handle({action:'registry-nv-next-search',document:'different',deadline:h.time+3500});
 assert.equal(wrong.ok,false);
});
test('a previous organization still painted after a new HTTP 200 cannot supply the next result',async()=>{
 const h=fixture({rows:[]});
 await h.search();
 await h.drive(h.api.handle({action:'registry-nv-next-search',document:'fixture',deadline:h.time+3500}));
 const original=h.context.document.querySelectorAll;
 const surviving={isConnected:true,innerText:'Old result',getClientRects:()=>[{}]};
 h.context.document.querySelectorAll=q=>q.includes('casex-data-table tbody tr')?[surviving]:original(q);
 await assert.rejects(h.drive(h.api.nvSearch({name:'Another organization',state:'NV',operation:'search'},h.time+6000)));
 assert.equal(h.clicks,2);
});
