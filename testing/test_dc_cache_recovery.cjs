// RLC uses independently captured source data. Mutations below are synthetic adverse controls.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/dc-rlc-cache-recovery-20261222.json','utf8'));
const candidate=fs.readFileSync('deployment/staging_connector/dc-boss-discovery.js','utf8');
const sender={id:'extension',frameId:0,tab:{id:700,windowId:4},url:'https://charityclarity-final-four-29-2.onrender.com/'};
function request(){const now=Date.now()/1000;return {state:'DC',operation:'discover',discovery_schema:1,
 ein:fixture.ein,name:fixture.organization,run_id:'a'.repeat(32),url:'https://boss.dc.gov/business/business-license-search',
 issued_at:now-1,expires_at:now+80,terms:fixture.contains_queries};}
function model(mode='healthy',source=candidate,onCancel=()=>{}){
 const handlers=new Set(),log=[];let query=null,searchType=null,queries=0,closed=false,attached=false;
 let counts={'Business Results':0,'Licensing Results':0},clockOffset=0;
 class Clock extends Date{static now(){return Date.now()+clockOffset;}}
 const emit=(method,params)=>{for(const handler of handlers)handler({tabId:901},method,params);};
 const body=()=>{
  if(searchType==='BusinessName')return structuredClone(fixture.completed_empty_searches[0]);
  const index=fixture.rendered.findIndex(r=>r.identifier===query);
  const result=structuredClone(fixture.license_responses[index]);
  if(mode==='changed'&&index===1)result.data.licensingResults[0].licenseeName='Different source record';
  if(mode==='secondary'&&index===2)result.data.licensingResults[0].licenseMultipleActivties=['Charitable Solicitation'];
  return result;
 };
 const rail={async acquire(){log.push('acquire');return {};},async release(){log.push('release');}};
 const chrome={runtime:{id:'extension',onMessage:{addListener(){}}},
  tabs:{async get(){return {...sender.tab,url:sender.url};},async create(){log.push('create');return {id:901};},async remove(){closed=true;}},
  debugger:{onEvent:{addListener:fn=>handlers.add(fn),removeListener:fn=>handlers.delete(fn)},
   async attach(){attached=true;},async detach(){attached=false;},
   async sendCommand(target,method,params={}){
    assert.equal(target.tabId,901);log.push(method);
    if(method==='Network.getResponseBody'){
     if(searchType==='BusinessName'&&query==='RLC')throw Error('Request content was evicted from inspector cache');
     return {body:JSON.stringify(body()),base64Encoded:false};
    }
    if(method!=='Runtime.evaluate')return {};
    const marker=params.expression.lastIndexOf(')(')+2,a=JSON.parse(params.expression.slice(marker,-2));let value;
    if(a.phase==='grid-seed')value={counts:{...counts}};
    else if(a.phase==='grid-count')value={counts:mode==='stale'?{'Business Results':0,'Licensing Results':0}:
      {'Business Results':444728,'Licensing Results':mode==='overbound'?21:3}};
    else if(a.phase==='type')value={next:'fill'};
    else if(a.phase==='fill')value={next:'submit'};
    else if(a.phase==='submit'){
     query=a.query;searchType=a.operation==='discover'?'BusinessName':'LicenseNumber';queries++;
     if(queries===3&&mode==='mid-cancel')onCancel();
     if(queries===3&&mode==='expired-hydration')clockOffset=91000;
     const id='request-'+queries;
     const progressCase=query==='RLC'&&['active-large','idle-large','unrelated-progress','expired-active','native-complete-delayed'].includes(mode);
     const nativeStart=1000,wallStart=Clock.now()/1000;
     const unavailable=mode==='http500'&&searchType==='BusinessName'&&query==='RLC'
       ||mode==='partial-hydration'&&searchType==='LicenseNumber'&&query===fixture.rendered[2].identifier;
     counts=searchType==='BusinessName'?{'Business Results':query==='RLC'?444728:0,'Licensing Results':query==='RLC'?3:0}:
      {'Business Results':0,'Licensing Results':1};
     emit('Network.requestWillBeSent',{requestId:id,...(progressCase?{timestamp:nativeStart,wallTime:wallStart}:{}),request:{url:'https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',
       method:'POST',postData:JSON.stringify({searchValue:query,searchType,matchType:searchType==='BusinessName'?'Contains':'Exact',token:'NEVER-EXPORT'})}});
     emit('Network.responseReceived',{requestId:id,...(progressCase?{timestamp:nativeStart+.1}:{}),response:{status:unavailable?500:200}});
     if(mode==='native-complete-delayed'&&query==='RLC'){
      clockOffset+=30000;
      for(const timestamp of [4,8,12,16])emit('Network.dataReceived',{requestId:id,timestamp:nativeStart+timestamp,dataLength:1000000});
     }else if(progressCase){
      const steps=mode==='expired-active'?10:3;
      for(let step=1;step<=steps;step++){
       clockOffset+=10000;
       if(mode!=='idle-large')emit('Network.dataReceived',{requestId:mode==='unrelated-progress'?'other-request':id,
        timestamp:nativeStart+step*10,dataLength:1000000});
      }
     }
     const observedNative=JSON.parse(fs.readFileSync('testing/fixtures/dc-rlc-live-timeout-20261223.json','utf8')).independent_native_source;
     emit('Network.loadingFinished',{requestId:id,...(progressCase?{timestamp:nativeStart+(mode==='native-complete-delayed'?observedNative.source_seconds:(mode==='expired-active'?100:30)+.1)}:{} )});value={next:'response'};
    }else if(['licensing','rows'].includes(a.phase)){
     let rendered=searchType==='BusinessName'?(query==='RLC'?structuredClone(fixture.rendered):[]):
       [{identifier:query,name:body().data.licensingResults[0].licenseeName}];
     if(mode==='partial-grid'&&searchType==='BusinessName'&&query==='RLC')rendered=rendered.slice(0,2);
     value={complete:true,count:rendered.length,rendered,url:request().url};
    }else value={waiting:true};
    return {result:{value:JSON.stringify(value)}};
   }}};
 const sandbox={chrome,CCSourceRail:rail,auroraBackgroundTrial:()=>true,URL,Date:Clock,Promise,JSON,Set,Uint8Array,TextDecoder,atob,
  setTimeout:(fn,ms)=>setTimeout(fn,ms===100?0:ms),clearTimeout,module:{exports:{}}};vm.runInNewContext(source,sandbox);
 return {api:sandbox.module.exports,log,rail,state:()=>({queries,closed,attached,handlers:handlers.size})};
}
async function release(model,d){
 const row=fixture.license_responses[0].data.licensingResults[0],inspect={...d,operation:'inspect',
  targets:[{identifier:row.licenseNumber,name:row.licenseeName,license_id:row.licenseId}]};delete inspect.terms;
 const held=await model.api.takeInspectionRail(inspect,sender,new AbortController().signal);
 if(held)await model.rail.release(held);
}
test('same complete Contains plan fails on deployed source capture and recovers all three full licenses',async()=>{
 const baseline=require('node:child_process').execFileSync('git',['show','192e52d2a2bf841f420669fac3c6b32369c0fe4e:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const d=request(),before=model('healthy',baseline),failed=await before.api.capture(d,sender,new AbortController().signal);
 assert.equal(failed.ok,false);assert.match(failed.reason,/evicted/);assert.equal(failed.completed_searches,1);
 const after=model(),result=await after.api.capture(d,sender,new AbortController().signal);
 assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.receipts.length,3);
 const r=result.receipts[1];assert.equal(r.comparison,'Contains');assert.equal(r.count,3);
 assert.deepEqual(Array.from(r.rows,x=>x.licenseNumber),fixture.rendered.map(x=>x.identifier));
 assert.equal(r.cache_recovery.licenses.length,3);assert.equal(after.state().queries,6);
 assert.equal(JSON.stringify(result).includes('NEVER-EXPORT'),false);
 assert.equal(after.log.filter(x=>x==='create').length,1);assert.equal(after.log.filter(x=>x==='acquire').length,1);
 assert.equal(result.request.expires_at,d.expires_at);await release(after,d);
 assert.deepEqual(after.state(),{queries:6,closed:true,attached:false,handlers:0});
});
test('stale, incomplete, changed, over-bound and HTTP failures never become a completed negative',async()=>{
 for(const mode of ['stale','partial-grid','changed','overbound','http500','partial-hydration']){
  const m=model(mode),result=await m.api.capture(request(),sender,new AbortController().signal);
  assert.equal(result.ok,false,mode);assert.equal(result.completed_searches,1,mode);
  assert.equal(result.receipts.length,1,mode);assert.equal(m.state().closed,true);assert.equal(m.state().handlers,0);
 }
});
test('a secondary charitable activity survives hydration for ordinary master inspection',async()=>{
 const m=model('secondary'),d=request(),result=await m.api.capture(d,sender,new AbortController().signal);
 assert.equal(result.ok,true,JSON.stringify(result));
 assert.deepEqual(Array.from(result.receipts[1].rows[2].licenseMultipleActivties),['Charitable Solicitation']);
 await release(m,d);
});
test('pre-cancelled work performs no new source request',async()=>{
 const m=model(),c=new AbortController();c.abort();const result=await m.api.capture(request(),sender,c.signal);
 assert.equal(result.ok,false);assert.equal(m.state().queries,0);assert.equal(m.log.includes('create'),false);
});

test('cancellation or expiry inside recovery never starts another allowance or issues a partial receipt',async()=>{
 for(const mode of ['mid-cancel','expired-hydration']){
  const c=new AbortController(),m=model(mode,candidate,()=>c.abort()),d=request();
  const result=await m.api.capture(d,sender,c.signal);
  assert.equal(result.ok,false,mode);assert.equal(result.completed_searches,1,mode);
  assert.equal(result.request.expires_at,d.expires_at);assert.equal(m.state().queries,3);
  assert.equal(m.api.pendingCaptureRails(),0);assert.equal(m.state().handlers,0);
 }
});

test('active large transfer reaches complete cache recovery within the unchanged lookup deadline',async()=>{
 const baseline=require('node:child_process').execFileSync('git',['show','2d39c2e:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const before=model('active-large',baseline),d=request(),failed=await before.api.capture(d,sender,new AbortController().signal);
 assert.equal(failed.ok,false);assert.equal(failed.reason,'source_response_timeout');
 const after=model('active-large'),result=await after.api.capture(d,sender,new AbortController().signal);
 assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.receipts.length,3);
 assert.equal(result.request.expires_at,d.expires_at);assert.equal(after.state().queries,6);await release(after,d);
});

test('idle transfer, another request activity and expiry cannot extend the allowance',async()=>{
 for(const mode of ['idle-large','unrelated-progress','expired-active']){
  const m=model(mode),d=request(),result=await m.api.capture(d,sender,new AbortController().signal);
  assert.equal(result.ok,false,mode);assert.equal(result.completed_searches,1,mode);
  assert.equal(result.request.expires_at,d.expires_at);assert.equal(m.state().queries,2,mode);
  assert.equal(m.state().handlers,0);assert.equal(m.state().attached,false);
 }
});

test('native source timestamps preserve a completed response when callback delivery is delayed',async()=>{
 const native=JSON.parse(fs.readFileSync('testing/fixtures/dc-rlc-live-timeout-20261223.json','utf8')).independent_native_source;
 assert.equal(native.http_status,200);assert.equal(native.completed_network,true);assert.ok(native.encoded_bytes>58000000);
 assert.ok(native.source_seconds<20);assert.match(native.capture_error,/evicted/);
 const baseline=require('node:child_process').execFileSync('git',['show','2d39c2e:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const before=model('native-complete-delayed',baseline),d=request();
 assert.equal((await before.api.capture(d,sender,new AbortController().signal)).reason,'source_response_timeout');
 const after=model('native-complete-delayed'),result=await after.api.capture(d,sender,new AbortController().signal);
 assert.equal(result.ok,true,JSON.stringify(result));assert.equal(result.request.expires_at,d.expires_at);await release(after,d);
});
