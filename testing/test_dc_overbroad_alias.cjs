// Original AU/BU/SU responses; Chrome transport and adverse mutations are models.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),zlib=require('node:zlib'),vm=require('node:vm');
const root='testing/fixtures/dc-overbroad-alias-20261228/';
const cases=JSON.parse(fs.readFileSync(root+'CASES.json','utf8')).cases;
const source=fs.readFileSync('deployment/staging_connector/dc-boss-discovery.js','utf8');
const prior=require('node:child_process').execFileSync('git',['show','2ed99d95d011126b3112caa966792ba791aef452:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
const api=require('../deployment/staging_connector/dc-boss-discovery.js');
const body=entry=>JSON.parse(zlib.gunzipSync(fs.readFileSync(root+entry.file)));
const counts=b=>({'Business Results':b.data.businessResults.length,'Licensing Results':b.data.licensingResults.length});
const sender={tab:{id:700,windowId:4},url:'https://charityclarity-final-four-29-2.onrender.com/'};
function fixtureBody(entry){
 const value=body(entry);
 return entry.receipt?{succeeded:true,messages:[],data:{businessResults:[],licensingResults:value.rows}}:value;
}
function model(item,code=source,mode='healthy'){
 const handlers=new Set(),queries=[];let query,comparison,closed=false,attached=false,offset=0;
 class Clock extends Date{static now(){return Date.now()+offset;}}
 const emit=(method,p)=>{for(const handler of handlers)handler({tabId:901},method,p);};
 const reply=()=>comparison==='Exact'?body(item.exact):fixtureBody(item.searches.find(x=>x.term===query));
 const rail={async acquire(){return {};},async release(){}};
 const chrome={runtime:{onMessage:{addListener(){}}},tabs:{async create(){return {id:901};},async remove(){closed=true;}},
  debugger:{onEvent:{addListener:h=>handlers.add(h),removeListener:h=>handlers.delete(h)},async attach(){attached=true;},async detach(){attached=false;},
   async sendCommand(target,method,p={}){
    if(method==='Network.getResponseBody'){
     if(mode==='exact-cache-loss'&&comparison==='Exact')throw Error('Request content was evicted from inspector cache');
     return {body:JSON.stringify(reply()),base64Encoded:false};
    }
    if(method!=='Runtime.evaluate')return {};
    const marker=p.expression.lastIndexOf(')(')+2,a=JSON.parse(p.expression.slice(marker,-2));let value;
    if(a.phase==='grid-seed')value={counts:{'Business Results':0,'Licensing Results':0}};
    else if(a.phase==='type')value={next:'fill'};
    else if(a.phase==='fill')value={next:'submit'};
    else if(a.phase==='submit'){
     query=a.query;comparison=a.exactName?'Exact':'Contains';queries.push({query,comparison});
     if(mode==='expired-exact'&&comparison==='Exact')offset=91000;
     const id='r'+queries.length;
     emit('Network.requestWillBeSent',{requestId:id,wallTime:Clock.now()/1000,request:{url:'https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',method:'POST',postData:JSON.stringify({searchValue:query,searchType:'BusinessName',matchType:comparison})}});
     emit('Network.responseReceived',{requestId:id,response:{status:mode==='exact-http-fail'&&comparison==='Exact'?503:200}});
     emit('Network.loadingFinished',{requestId:id});value={next:'response'};
    }else if(a.phase==='narrowing-count'){
     value=mode==='filter-changed'?{error:'source_filter_changed'}:{counts:counts(reply()),url:'https://boss.dc.gov/business/business-license-search'};
     if(mode==='stale-count'){value.counts['Licensing Results']=1;offset=91000;}
    }else if(['licensing','rows'].includes(a.phase)){
     const rows=reply().data.licensingResults;
     value={complete:true,count:rows.length,rendered:rows.map(r=>({identifier:r.licenseNumber,name:r.licenseeName.trim()})),url:'https://boss.dc.gov/business/business-license-search'};
    }else value={waiting:true};
    return {result:{value:JSON.stringify(value)}};
   }}};
 const box={chrome,CCSourceRail:rail,auroraBackgroundTrial:()=>true,URL,Date:Clock,Promise,JSON,Set,Uint8Array,TextDecoder,atob,
  setTimeout:(fn,ms)=>setTimeout(fn,ms===100?0:ms),clearTimeout,module:{exports:{}}};vm.runInNewContext(code,box);
 return {api:box.module.exports,queries,state:()=>({closed,attached,handlers:handlers.size})};
}
function request(item){const now=Date.now()/1000;return {state:'DC',operation:'discover',discovery_schema:1,ein:item.ein,name:item.organization,run_id:'a'.repeat(32),url:'https://boss.dc.gov/business/business-license-search',issued_at:now-1,expires_at:now+80,terms:item.terms};}
test('three original overlimit responses fail ACH and recover within the unchanged complete-name plan',async()=>{
 for(const item of cases){
  const d=request(item),before=model(item,prior),old=await before.api.capture(d,sender,new AbortController().signal);
  assert.equal(old.ok,false);assert.equal(old.reason,'source_response_incomplete');
  const after=model(item),out=await after.api.capture(d,sender,new AbortController().signal);
  assert.equal(out.ok,true,JSON.stringify(out));assert.equal(out.receipts.length,item.terms.length);
  assert.deepEqual(Array.from(out.receipts,r=>r.term),item.terms);
  const narrowed=out.receipts.find(r=>r.term===item.alias);
  assert.equal(narrowed.comparison,'Exact Match');assert.equal(narrowed.count,0);
  assert.ok(narrowed.narrowing.counts['Licensing Results']>5000);
  assert.equal(out.request.expires_at,d.expires_at);
  assert.equal(after.queries.filter(q=>q.comparison==='Exact').length,1);
  // Release the existing short continuation rail timer after the model run.
  const r=item.details[0];
  if(r){const row=out.receipts.flatMap(x=>x.rows).find(v=>v.licenseNumber===r.identifier);const inspect={...d,operation:'inspect',targets:[{identifier:row.licenseNumber,name:row.licenseeName,license_id:row.licenseId}]};delete inspect.terms;const held=await after.api.takeInspectionRail(inspect,sender,new AbortController().signal);}
  assert.deepEqual(after.state(),{closed:true,attached:false,handlers:0});
 }
});
test('failed, stale, changed, expired and cache-evicted exact searches remain failures and clean up',async()=>{
 for(const mode of ['filter-changed','stale-count','exact-http-fail','expired-exact','exact-cache-loss']){
  const instance=model(cases[0],source,mode),out=await instance.api.capture(request(cases[0]),sender,new AbortController().signal);
  assert.equal(out.ok,false,mode);assert.ok(instance.queries.filter(q=>q.comparison==='Exact').length<=1);
  assert.deepEqual(instance.state(),{closed:true,attached:false,handlers:0});
 }
});
test('narrowing does not admit full names, four-letter names, acronym-only inputs, small grids or source failures',()=>{
 const item=cases[0],wide=fixtureBody(item.searches.find(x=>x.term==='AU')),d=request(item);
 assert.throws(()=>api.publicRows(wide),/source_response_incomplete/);
 assert.equal(api.overbroadAlias(wide,d,'AMERICAN UNIVERSITY'),null);
 assert.equal(api.overbroadAlias(wide,d,'CARE'),null);
 assert.equal(api.overbroadAlias(wide,{...d,terms:['AU']},'AU'),null);
 assert.equal(api.overbroadAlias(wide,{...d,operation:'inspect'},'AU'),null);
 assert.equal(api.overbroadAlias({...wide,succeeded:false},d,'AU'),null);
 for(const entry of ['STETSON-EXACT-POSITIVE','NCUF-EXACT-POSITIVE','TENNESSEE-EXACT-POSITIVE'])assert.equal(api.publicRows(body({file:entry+'.json.gz'})).length,1);
});
