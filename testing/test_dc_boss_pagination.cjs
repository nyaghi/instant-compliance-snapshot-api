const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('deployment/staging_connector/dc-boss-discovery.js','utf8');
const reader=require('../deployment/staging_connector/dc-boss-discovery.js');
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/dc-boss-discovery-source.json','utf8'));
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
const origin='https://charityclarity-final-four-29-2.onrender.com/',search='https://boss.dc.gov/business/business-license-search';
function model(item,mode='healthy'){
 const rows=Array.from({length:201},(_,i)=>({...fixture.search.data.licensingResults[0],
  licenseId:i.toString(16).padStart(8,'0')+'-0000-4000-8000-000000000001',licenseNumber:String(700000000000+i),
  licenseeName:i===200?item.name:'Unrelated Public Business '+i}));
 const handlers=new Set();let phaseClicks=0,queries=0,closed=false,now=Date.now();
 const emit=(method,params)=>{for(const f of handlers)f({tabId:901},method,params);};
 const chrome={runtime:{id:'local',onMessage:{addListener(){}}},tabs:{async get(){return{id:700,windowId:4,url:origin};},async create(){closed=false;return{id:901};},async remove(){closed=true;}},
  debugger:{async attach(){},async detach(){},onEvent:{addListener:f=>handlers.add(f),removeListener:f=>handlers.delete(f)},async sendCommand(_,method,p={}){
   if(method==='Network.getResponseBody')return{body:JSON.stringify({succeeded:true,messages:[],data:{businessResults:[],licensingResults:rows}})};
   if(method!=='Runtime.evaluate')return{};
   const a=JSON.parse(p.expression.slice(p.expression.lastIndexOf(')(')+2,-2));let out;
   if(a.phase==='type')out={next:'fill'};
   else if(a.phase==='fill')out={next:'submit'};
   else if(a.phase==='submit'){
    const id='q'+(++queries);emit('Network.requestWillBeSent',{requestId:id,request:{url:'https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',method:'POST',postData:JSON.stringify({searchValue:a.query,searchType:'BusinessName',matchType:'Contains'})}});
    emit('Network.responseReceived',{requestId:id,response:{status:200}});emit('Network.loadingFinished',{requestId:id});out={next:'response'};
   }else if(a.phase==='page-next'){
    phaseClicks++;
    if(mode==='deadline')now+=100000;
    out={next:'rows'};
   }else{
    const slice=rows.slice(a.pageOffset,a.pageOffset+100).map(r=>({identifier:r.licenseNumber,name:r.licenseeName}));
    if(mode==='changed'&&a.pageOffset===100)slice[0].name+=' OTHER ENTITY';
    if(mode==='skipped'&&a.pageOffset===100)slice.shift();
    out={page:true,offset:a.pageOffset,count:201,rendered:slice,hasNext:a.pageOffset+slice.length<201,url:search};
   }
   return{result:{value:JSON.stringify(out)}};
  }}};
 const Clock=class extends Date{static now(){return now;}};
 const context={chrome,CCSourceRail:{async acquire(){return{};},async release(){}},auroraBackgroundTrial:()=>true,Date:Clock,Promise,JSON,Set,Uint8Array,TextDecoder,atob,
  setTimeout:(f,ms)=>setTimeout(f,ms===100?0:ms),clearTimeout,module:{exports:{}}};
 vm.runInNewContext(source,context);
 return{api:context.module.exports,state:()=>({phaseClicks,queries,closed,handlers:handlers.size})};
}
const sender={tab:{id:700,windowId:4},url:origin};
function request(item){const now=Date.now()/1000;return{state:'DC',operation:'discover',discovery_schema:1,
 name:item.name,ein:item.ein,run_id:'a'.repeat(32),url:search,issued_at:now-1,expires_at:now+80,terms:[item.name]};}

test('500 distinct organizations: collector binds all pages to one query before issuing its complete receipt',async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const item of roster){
  const m=model(item),d=request(item),out=await m.api.capture(d,sender,new AbortController().signal);
  assert.equal(out.ok,true,JSON.stringify(out));assert.equal(out.receipts.length,1);
  assert.equal(out.receipts[0].rows.length,201);assert.equal(out.receipts[0].rows[200].licenseeName,item.name);
  assert.equal(out.request.expires_at,d.expires_at);assert.equal(m.state().phaseClicks,2);assert.equal(m.state().queries,1);
  assert.equal(m.state().closed,true);assert.equal(m.state().handlers,0);
  const inspect={...d,operation:'inspect',targets:[{identifier:'700000000200',license_id:'000000c8-0000-4000-8000-000000000001',name:item.name}]};delete inspect.terms;
  const rail=await m.api.takeInspectionRail(inspect,sender,new AbortController().signal);assert.ok(rail);
 }
});
test('changed, skipped or deadline-cut pages produce no completed query receipt',async()=>{
 for(const mode of ['changed','skipped','deadline']){
  const m=model(roster[0],mode),out=await m.api.capture(request(roster[0]),sender,new AbortController().signal);
  assert.equal(out.ok,false,mode);assert.equal(out.receipts.length,0,mode);
  assert.equal(m.state().closed,true);assert.equal(m.state().handlers,0);
 }
});
test('actual PHA response reproduces baseline rejection and retains all 1014 rows in the bounded reader',()=>{
 const body=JSON.parse(fs.readFileSync(process.env.CC_DC_PHA_RESPONSE,'utf8'));
 const baseline=require('node:child_process').execFileSync('git',['show','e956c6c:deployment/staging_connector/dc-boss-discovery.js'],{encoding:'utf8'});
 const c={module:{exports:{}}};vm.runInNewContext(baseline,c);
 assert.throws(()=>c.module.exports.publicRows(body),/source_response_incomplete/);
 assert.equal(reader.publicRows(body).length,1014);
 const large={succeeded:true,messages:[],data:{businessResults:[],licensingResults:Array(5001).fill(body.data.licensingResults[0])}};
 assert.throws(()=>reader.publicRows(large),/source_response_incomplete/);
});
