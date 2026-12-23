const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('deployment/staging_connector/dc-boss-discovery.js','utf8');
const reader=require('../deployment/staging_connector/dc-boss-discovery.js');
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/dc-boss-discovery-source.json','utf8'));
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
function request(item,operation='discover'){
 const now=Date.now()/1000;
 return {state:'DC',operation,discovery_schema:1,ein:item.ein,name:item.name,run_id:'a'.repeat(32),
  url:'https://boss.dc.gov/business/business-license-search',issued_at:now-1,expires_at:now+80,
  ...(operation==='discover'?{terms:[item.name]}:{targets:[{identifier:'400220000271',name:item.name,license_id:'52201114-3552-4e19-83da-d4ba86be7f0c'}]})};
}
function browserModel(item,mode='healthy',code=source){
 const handlers=new Set(),log=[];let closed=false,attached=false,queries=0,submittedAt=0,capabilityListener,buffers={};
 const body=structuredClone(fixture.search);body.token='MUST-NOT-BE-EXPORTED';body.data.licensingResults[0].licenseeName=item.name;
 if(mode==='edge-whitespace')body.data.licensingResults[0].licenseeName=' \t'+item.name+' \n';
 if(mode==='changed-name')body.data.licensingResults[0].licenseeName=item.name+' DIFFERENT';
 const emit=(method,params)=>{for(const h of handlers)h({tabId:901},method,params);};
 const chrome={runtime:{id:'local-extension',onMessage:{addListener(fn){capabilityListener=fn;}}},
  tabs:{async get(id){assert.equal(id,700);return {id,windowId:4,url:'https://charityclarity-final-four-29-2.onrender.com/'};},async create(options){assert.equal(options.active,false);closed=false;log.push('create');return {id:901};},async remove(id){assert.equal(id,901);closed=true;log.push('remove');}},
  windows:{async remove(){throw Error('No window created in the background-tab model');}},
  debugger:{onEvent:{addListener:h=>handlers.add(h),removeListener:h=>handlers.delete(h)},
   async attach(target){assert.equal(target.tabId,901);attached=true;log.push('attach');},
   async detach(){attached=false;log.push('detach');},
   async sendCommand(target,method,params={}){
    assert.equal(target.tabId,901);assert.equal(closed,false);assert.equal(attached,true);log.push(method);
    if(method==='Network.enable')buffers=params;
    if(method==='Network.getResponseBody'){
     if(mode==='cache-eviction'&&!(buffers.maxResourceBufferSize>=64*1024*1024&&buffers.maxTotalBufferSize===96*1024*1024))throw Error('Request content was evicted from inspector cache');
     return {body:JSON.stringify(body),base64Encoded:false};
    }
    if(method!=='Runtime.evaluate')return {};
    const marker=params.expression.lastIndexOf(')(')+2;
    const a=JSON.parse(params.expression.slice(marker,-2));
    let value;
    if(mode==='verification')value={error:'source_verification_required'};
    else if(a.phase==='type')value={next:'fill'};
    else if(a.phase==='fill')value={next:'submit'};
    else if(a.phase==='submit'){
     queries++;const id='query-'+queries;submittedAt=Date.now()/1000;
     emit('Network.requestWillBeSent',{requestId:id,request:{url:'https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',method:'POST',postData:JSON.stringify({searchType:a.operation==='discover'?'BusinessName':'LicenseNumber',searchValue:a.query,matchType:a.operation==='discover'?'Contains':'Exact',token:'MUST-NOT-BE-EXPORTED'})}});
     emit('Network.responseReceived',{requestId:id,response:{status:mode==='http500'?500:200}});
     emit('Network.loadingFinished',{requestId:id});value={next:'response'};
    }else if(['licensing','rows'].includes(a.phase))value=a.operation==='discover'
      ?{complete:true,count:1,url:'https://boss.dc.gov/business/business-license-search',rendered:[{identifier:mode==='changed-row'?'999999999999':'400220000271',name:item.name}]}
      :{next:'detail'};
    else if(a.phase==='detail')value={url:fixture.detail.url,public_text:fixture.detail.public_text.replaceAll('SOCIETY FOR SCHOLARLY PUBLISHING',item.name)};
    else value={waiting:true};
    return {result:{value:JSON.stringify(value)}};
   }}
 };
 const rail={async acquire(sender,state,until,id,signal){assert.equal(state,'DC');assert.equal(id,'a'.repeat(32));assert.ok(until<Date.now()+90000);if(signal?.aborted)throw Error('source_cancelled');if(mode==='handoff-contention'&&log.includes('acquire'))throw Error('source_rail_wait_deadline');log.push('acquire');return {};},async release(){log.push('release');}};
 const sandbox={chrome,CCSourceRail:rail,auroraBackgroundTrial:()=>true,URL,Date,Promise,JSON,Set,Uint8Array,TextDecoder,atob,AbortController,
  setTimeout:(fn,ms)=>setTimeout(fn,ms===100?0:ms),clearTimeout,module:{exports:{}}};
 vm.runInNewContext(code,sandbox);
 return {api:sandbox.module.exports,log,releaseRail:rail.release,state:()=>({closed,attached,handlers:handlers.size,queries,submittedAt}),
  capabilityReply(){let reply;capabilityListener({action:'cc-dc-boss-capability'},
    {id:'local-extension',frameId:0,tab:{id:700},url:'https://charityclarity-final-four-29-2.onrender.com/'},r=>{reply=r;});return reply;}};
}
const sender={tab:{id:700,windowId:4},url:'https://charityclarity-final-four-29-2.onrender.com/'};
async function completeHandoff(model,d){
 if(d.operation==='discover'){
  const inspect={...d,operation:'inspect',targets:[{identifier:'400220000271',name:d.name,license_id:'52201114-3552-4e19-83da-d4ba86be7f0c'}]};delete inspect.terms;
  const held=await model.api.takeInspectionRail(inspect,sender,new AbortController().signal);
  assert.ok(held);await model.releaseRail(held);return;
 }
 const rail=await model.api.takeCaptureRail({...d,operation:'detail',deadline_schema:1,
    identifier:d.targets[0].identifier,name:d.targets[0].name},sender,new AbortController().signal);
 assert.ok(rail);assert.equal(model.api.pendingCaptureRails(),0);await model.releaseRail(rail);
}

test('500 distinct roster inputs in a controlled source model: shared deadline and clean ownership',async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const item of roster){
  for(const operation of ['discover','inspect']){
   const d=request(item,operation),model=browserModel(item);
   assert.equal(model.capabilityReply().panel_reader,'selected-licensing-panel-v6');
   assert.equal(model.api.valid(d),true);
   const r=await model.api.capture(d,sender,new AbortController().signal);
   assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.request,d);
   await completeHandoff(model,d);
   if(operation==='discover'){
    assert.equal(r.receipts.length,1);assert.equal(r.receipts[0].term,item.name);
    assert.equal(r.receipts[0].rows[0].licenseeName,item.name);
    assert.ok(r.receipts[0].submitted_at>=model.state().submittedAt,'Receipt must use the observed matching request, not form preparation');
    assert.ok(r.receipts[0].submitted_at<=r.receipts[0].completed_at);
    assert.equal(JSON.stringify(r).includes('MUST-NOT-BE-EXPORTED'),false);
   }else assert.ok(r.details[0].public_text.includes(item.name));
   assert.equal(model.state().closed,true);assert.equal(model.state().attached,false);assert.equal(model.state().handlers,0);
   assert.equal(model.state().queries,1);assert.equal(model.log.at(-1),'release');
  }
 }
});

test('500 controlled roster inputs retain modeled response bodies without replaying searches',async()=>{
 for(const item of roster){
  const d=request(item),model=browserModel(item,'cache-eviction');
  const result=await model.api.capture(d,sender,new AbortController().signal);
  assert.equal(result.ok,true,JSON.stringify(result));
  assert.equal(result.receipts[0].term,item.name);assert.equal(model.state().queries,1);
  await completeHandoff(model,d);
  assert.equal(model.state().closed,true);assert.equal(model.state().attached,false);
 }
 const deployed=require('node:child_process').execFileSync('git',['show','192e52d2a2bf841f420669fac3c6b32369c0fe4e:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const baseline=deployed.replace(/await command\('Network.enable',\{[\s\S]*?\}\);/,
  "await command('Network.enable');");
 assert.notEqual(baseline,source);
 const old=browserModel(roster[0],'cache-eviction',baseline);
 const failure=await old.api.capture(request(roster[0]),sender,new AbortController().signal);
 assert.equal(failure.ok,false);assert.match(failure.reason,/evicted from inspector cache/);
 assert.equal(old.state().queries,1);assert.equal(old.state().closed,true);
});

test('500 distinct organizations retain one position across discovery, inspection and capture despite a busy competing queue',async()=>{
 for(const item of roster){
  const model=browserModel(item,'handoff-contention'),d=request(item);
  const searched=await model.api.capture(d,sender,new AbortController().signal);assert.equal(searched.ok,true);
  const inspect={...d,operation:'inspect',targets:[{identifier:'400220000271',name:item.name,license_id:'52201114-3552-4e19-83da-d4ba86be7f0c'}]};delete inspect.terms;
  const observed=await model.api.capture(inspect,sender,new AbortController().signal);
  assert.equal(observed.ok,true,JSON.stringify(observed));assert.equal(observed.timing.inspection_handoff_reused,true);
  assert.equal(observed.request.expires_at,d.expires_at);assert.equal(observed.details.length,1);
  await completeHandoff(model,inspect);
  assert.equal(model.log.filter(x=>x==='acquire').length,1);assert.equal(model.log.filter(x=>x==='release').length,1);
  assert.equal(model.state().handlers,0);assert.equal(model.state().attached,false);
 }
});

test('reported YWCA handoff loses its position on the deployed baseline under the same competing queue',async()=>{
 const baseline=require('node:child_process').execFileSync('git',['show','066a38c:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const item={name:'YWCA USA, Inc',ein:'131624103'},model=browserModel(item,'handoff-contention',baseline),d=request(item);
 assert.equal((await model.api.capture(d,sender,new AbortController().signal)).ok,true);
 const inspect={...d,operation:'inspect',targets:[{identifier:'400220000271',name:item.name,license_id:'52201114-3552-4e19-83da-d4ba86be7f0c'}]};delete inspect.terms;
 const result=await model.api.capture(inspect,sender,new AbortController().signal);
 assert.equal(result.ok,false);assert.equal(result.reason,'source_rail_wait_deadline');assert.equal(result.completed_details,0);
});

test('verification, HTTP refusal and changed source rows cannot become completed searches',async()=>{
 for(const mode of ['verification','http500','changed-row']){
  const model=browserModel(roster[0],mode),r=await model.api.capture(request(roster[0]),sender,new AbortController().signal);
  assert.equal(r.ok,false);assert.equal(r.receipts.length,0);assert.equal(model.state().closed,true);assert.equal(model.state().handlers,0);
  assert.ok(['source_verification_required','source_http_500','source_rendered_rows_changed'].includes(r.reason));
 }
});

test('successive discovery terms stay on the owned search form without document reloads',async()=>{
 const item=roster[0],d=request(item),model=browserModel(item);
 d.terms=[item.name,item.name+' Foundation',item.name+' Organization'];
 const result=await model.api.capture(d,sender,new AbortController().signal);
 assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.receipts.length,3);
 assert.equal(model.state().queries,3);assert.equal(model.log.includes('Page.navigate'),false);
 assert.equal(model.state().closed,true);assert.equal(model.state().attached,false);
});

test('cancellation performs no source work and unknown scope fields are refused',async()=>{
 const controller=new AbortController();controller.abort();const model=browserModel(roster[0]);
 const r=await model.api.capture(request(roster[0]),sender,controller.signal);assert.equal(r.ok,false);assert.equal(model.log.includes('create'),false);
 const d=request(roster[0]);
 for(const changes of [{state:'NC'},{ein:'000000000'},{url:'https://other.test/'},{discovery_schema:true},{run_id:'b'},
  {issued_at:d.issued_at-100},{expires_at:d.issued_at-1},{terms:[d.name,d.name]},{terms:['']},{token:'account-token'}])
  assert.equal(reader.valid({...d,...changes}),false,JSON.stringify(changes));
});

test('only public license fields leave the browser; incomplete source envelopes are rejected',()=>{
 const body=structuredClone(fixture.search);body.token='secret';body.data.licensingResults[0].privateField='secret';
 const rows=reader.publicRows(body);assert.equal(JSON.stringify(rows).includes('secret'),false);
 for(const change of [{succeeded:false},{messages:['Rejected']},{data:{businessResults:[],licensingResults:null}},
  {data:{businessResults:[],licensingResults:[],nextPage:'hidden'}}])assert.throws(()=>reader.publicRows({...body,...change}));
});

test('500 controlled roster inputs: boundary whitespace preserves discovery and identity checks',async()=>{
 assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 const proof=[];
 for(const item of roster){
  for(const operation of ['discover','inspect']){
   const model=browserModel(item,'edge-whitespace'),d=request(item,operation),r=await model.api.capture(d,sender,new AbortController().signal);
   assert.equal(r.ok,true,JSON.stringify(r));
   await completeHandoff(model,d);
   if(operation==='discover')assert.equal(r.receipts[0].rows[0].licenseeName,item.name);
   else assert.ok(r.details[0].public_text.includes(item.name));
   assert.equal(model.state().queries,1);assert.equal(model.state().closed,true);assert.equal(model.state().handlers,0);
   const changed=browserModel(item,'changed-name'),bad=await changed.api.capture(request(item,operation),sender,new AbortController().signal);
   assert.equal(bad.ok,false);assert.equal(bad.receipts.length,0);assert.equal(bad.details.length,0);
   assert.equal(bad.reason,operation==='discover'?'source_rendered_rows_changed':'source_selected_license_changed');
  }
  const body=structuredClone(fixture.search),r=body.data.licensingResults[0];
  r.licenseeName=' '+item.name.replace(/ /,'  ')+' ';
  assert.equal(reader.publicRows(body)[0].licenseeName,item.name.replace(/ /,'  '),'Internal whitespace stays exact');
  for(const invalid of [null,3,{},' '.repeat(301),' '+('X'.repeat(300))]){
   r.licenseeName=invalid;assert.throws(()=>reader.publicRows(body),/source_row_invalid/);
  }
  proof.push({ein:item.ein,name:item.name,discovery_and_inspection:true,changed_identity_rejected:true,raw_size_and_type_guards:true});
 }
 if(process.env.CC_DC_BOSS_WHITESPACE_PROOF)fs.writeFileSync(process.env.CC_DC_BOSS_WHITESPACE_PROOF,JSON.stringify({passed:true,state:'DC',distinct_organization_inputs:500,independently_evidenced_organizations:0,qualifies_for_500_organization_gate:false,live_searches:0,controlled_source_conditions:true,rows:proof},null,2));
});

test('actual Women in Science response agrees with rendered rows but remains unrelated to Women in Mathematics',()=>{
 const observed=JSON.parse(fs.readFileSync('testing/fixtures/dc-boss-women-whitespace.json','utf8'));
 const body={...structuredClone(fixture.search),data:observed.body.data};
 const visible=observed.visible_rows.map(r=>({identifier:r.identifier,name:r.name.trim()}));
 const rows=reader.publicRows(body);
 assert.deepEqual(rows.map(r=>({identifier:r.licenseNumber,name:r.licenseeName})),visible);
 assert.ok(rows.every(r=>r.licenseeName.includes('SCIENCE')&&!r.licenseeName.includes('MATHEMATICS')));
 const old=require('node:child_process').execFileSync('git',['show','e48848c:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const context={module:{exports:{}}};vm.runInNewContext(old,context);
 assert.notEqual(JSON.stringify(context.module.exports.publicRows(body).map(r=>({identifier:r.licenseNumber,name:r.licenseeName}))),JSON.stringify(visible));
});

test('the page enables BOSS only after the installed worker acknowledges the exact capability, including early document startup',async()=>{
 const bridge=fs.readFileSync('deployment/staging_connector/desktop-source-bridge.js','utf8');
 for(const [ready,early,panel]of [[true,false,'selected-licensing-panel-v6'],[true,true,'selected-licensing-panel-v6'],[true,false,'selected-licensing-panel-v5'],[true,true,'selected-licensing-panel-v5'],[true,false,'selected-licensing-panel-v4'],[true,true,'selected-licensing-panel-v4'],[true,false,'selected-licensing-panel-v3'],[true,false,'selected-licensing-panel-v2'],[true,true,'selected-licensing-panel-v2'],[true,false,'selected-licensing-panel-v1'],[true,false,null],[false,false,null]]){
  let listener;const document={documentElement:early?null:{dataset:{}},addEventListener:(event,fn)=>{assert.equal(event,'DOMContentLoaded');listener=fn;}};
  const window={addEventListener(){}};window.top=window;
  const context={window,document,location:{origin:'https://charityclarity-final-four-29-2.onrender.com'},
   chrome:{runtime:{getManifest:()=>JSON.parse(fs.readFileSync('deployment/staging_connector/manifest.json','utf8')),sendMessage:async m=>{assert.equal(m.action,'cc-dc-boss-capability');return {ok:ready,capability:ready?'dc-boss-discovery-v1':'legacy',...(panel?{panel_reader:panel}:{})};}}}};
  vm.runInNewContext(bridge,context);await new Promise(setImmediate);
  if(early){document.documentElement={dataset:{}};listener();}
  assert.equal(document.documentElement.dataset.ccDcBossSearch,ready?'1':undefined);
  assert.equal(document.documentElement.dataset.ccDcBossPanel,ready&&panel?'1':undefined);
  assert.equal(document.documentElement.dataset.ccDcBossPagination,ready&&['selected-licensing-panel-v2','selected-licensing-panel-v3','selected-licensing-panel-v4','selected-licensing-panel-v5','selected-licensing-panel-v6'].includes(panel)?'1':undefined);
  assert.equal(document.documentElement.dataset.ccDcBossFullPage,ready&&['selected-licensing-panel-v3','selected-licensing-panel-v4','selected-licensing-panel-v5','selected-licensing-panel-v6'].includes(panel)?'1':undefined);
  assert.equal(document.documentElement.dataset.ccDcBossMixedLicenses,ready&&['selected-licensing-panel-v4','selected-licensing-panel-v5','selected-licensing-panel-v6'].includes(panel)?'1':undefined);
  assert.equal(document.documentElement.dataset.ccDcBossSearchReuse,ready&&['selected-licensing-panel-v5','selected-licensing-panel-v6'].includes(panel)?'1':undefined);
  assert.equal(document.documentElement.dataset.ccDcBossLegacyPermitNumbers,ready&&panel==='selected-licensing-panel-v6'?'1':undefined);
 }
});
