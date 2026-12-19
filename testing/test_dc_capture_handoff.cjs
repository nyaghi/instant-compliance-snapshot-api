const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const path='deployment/staging_connector/',read=n=>fs.readFileSync(path+n,'utf8'),old=n=>cp.execFileSync('git',['show','367250a:'+path+n],{encoding:'utf8'});
const discovery=read('dc-boss-discovery.js'),pixels=read('dc-boss-source.js'),oldDiscovery=old('dc-boss-discovery.js'),oldPixels=old('dc-boss-source.js');
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/dc-boss-discovery-source.json','utf8'));
const initial=Date.now(),SEARCH='https://boss.dc.gov/business/business-license-search',DETAIL='https://boss.dc.gov/licensing/license-details';
const sender={tab:{id:700,windowId:4},url:'https://charityclarity-final-four-29-2.onrender.com/?collector_layout=duo&aurora_connector_test=background',documentId:'original-document'};
function requests(item){
 const base={state:'DC',ein:item.ein,run_id:'a'.repeat(32),issued_at:(initial-70000)/1000,expires_at:(initial+20000)/1000,url:SEARCH};
 return {inspect:{...base,discovery_schema:1,name:item.name,operation:'inspect',targets:[{identifier:'400220000271',name:item.name,license_id:'52201114-3552-4e19-83da-d4ba86be7f0c'}]},
  capture:{...base,deadline_schema:1,name:item.name,operation:'detail',identifier:'400220000271',raw_status:'Active',expiration:'2028-01-31'}};
}
function model(item,baseline=false,background=true){
 let now=initial,nextTimer=0,nextTab=900,acquired=0,released=0,lease=null,stolen=false,submissions=0,shot=0,originChange=null,originBlocked=false;
 const timers=new Map(),tabs=new Set(),attached=new Set(),listeners=new Set(),d=requests(item);
 class Clock extends Date{static now(){return now;}}
 const timeout=(fn,ms)=>{const id=++nextTimer;timers.set(id,{fn,at:now+ms});if(ms===100)queueMicrotask(()=>{if(timers.delete(id)){now+=100;fn();}});return id;};
 const advance=async ms=>{now+=ms;for(const [id,t] of [...timers])if(t.at<=now&&timers.delete(id))t.fn();await Promise.resolve();};
 const fields={Licensee:item.name,'Trade Name':'N/A','License Category':'Charitable Services','License Activity':'Charitable Solicitation','License Number':d.capture.identifier,'Premise Address':'LOCAL modeled organization office','License Status':'Active','Issue Date':'01/23/2022','Expiration Date':'01/31/2028'};
 const text='License Information\n'+Object.entries(fields).map(([k,v])=>k+'\n'+v).join('\n')+'\nLicensee Information\n';
 const body=structuredClone(fixture.search);body.data.licensingResults[0].licenseeName=item.name;
 const emit=(tabId,method,params)=>{for(const fn of listeners)fn({tabId},method,params);};
 const rail={async acquire(){acquired++;if(stolen){now=d.capture.expires_at*1000-8000;throw Error('source_rail_wait_deadline');}assert.equal(lease,null);lease={job:{},marker:'same existing position'};return lease;},async release(value){assert.equal(value,lease);lease=null;released++;stolen=true;}};
 const chrome={runtime:{id:'local',onMessage:{addListener(){}}},tabs:{async get(id){assert.equal(id,sender.tab.id);if(originBlocked)return new Promise(()=>{});return {id,windowId:sender.tab.windowId,url:sender.url,...originChange};},async create(){const id=++nextTab;tabs.add(id);return {id};},async remove(id){assert.ok(tabs.delete(id));}},
  debugger:{onEvent:{addListener:f=>listeners.add(f),removeListener:f=>listeners.delete(f)},async attach(t){attached.add(t.tabId);},async detach(t){attached.delete(t.tabId);},async sendCommand(t,method,p={}){
   assert.ok(attached.has(t.tabId));
   if(method==='Page.getLayoutMetrics')return {cssContentSize:{width:1280,height:1600}};
   if(method==='Page.captureScreenshot'){shot++;now+=2500;return {data:'TE9DQUwgTU9ERUxFRCBPSkxZIE5PVCBTVEFURSBFVklERU5DRQ=='};}
   if(method==='Network.getResponseBody')return {body:JSON.stringify(body),base64Encoded:false};
   if(method!=='Runtime.evaluate')return {};
   const a=JSON.parse(p.expression.slice(p.expression.lastIndexOf(')(')+2,-2));let value;
   if(a.d){value=a.phase==='type'?{next:'metadata'}:{url:DETAIL,ready:'complete',text,capture_fit:{ok:true},position:{x:0,y:0,width:1280,content:[]}};}
   else if(a.phase==='type')value={next:'fill'};
   else if(a.phase==='fill')value={next:'submit'};
   else if(a.phase==='submit'){
    submissions++;const id='query-'+submissions;
    emit(t.tabId,'Network.requestWillBeSent',{requestId:id,request:{url:'https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',method:'POST',postData:JSON.stringify({searchType:'LicenseNumber',searchValue:a.query,matchType:'Exact'})}});
    emit(t.tabId,'Network.responseReceived',{requestId:id,response:{status:200}});emit(t.tabId,'Network.loadingFinished',{requestId:id});value={next:'response'};
   }else if(['licensing','rows'].includes(a.phase))value={next:'detail'};
   else if(a.phase==='detail')value={url:DETAIL,public_text:text};
   else value={waiting:true};
   return {result:{value:JSON.stringify(value)}};
  }}};
 const context={module:{exports:{}},chrome,CCSourceRail:rail,auroraBackgroundTrial:()=>background,Date:Clock,URL,AbortController,Uint8Array,TextDecoder,atob,setTimeout:timeout,clearTimeout:id=>timers.delete(id)};
 vm.runInNewContext(baseline?oldDiscovery:discovery,context);const api=context.module.exports;
 vm.runInNewContext(baseline?oldPixels:pixels,context);const source=context.module.exports;
 return {api,source,d,rail,fields,advance,changeOrigin:value=>{originChange=value;},blockOrigin:()=>{originBlocked=true;},state:()=>({now,acquired,released,lease,stolen,submissions,shot,timers:timers.size,tabs:tabs.size,attached:attached.size,listeners:listeners.size})};
}
test('500 distinct organizations: retain the inspected position across interpretation instead of losing it to the next collector',async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);const rows=[];
 for(const item of roster){
  for(const baseline of [true,false]){
   const m=model(item,baseline),inspected=await m.api.capture(m.d.inspect,sender,new AbortController().signal);
   assert.equal(inspected.ok,true);assert.equal(inspected.details.length,1);assert.equal(m.state().tabs,0);assert.equal(m.state().attached,0);assert.equal(m.state().listeners,0);
   assert.equal(m.state().submissions,1);await m.advance(1000);
   const captured=await m.source.capture(m.d.capture,sender,new AbortController().signal);
   if(baseline){assert.equal(captured.ok,false);assert.equal(captured.reason,'source_rail_wait_deadline');assert.equal(m.state().acquired,2);}
   else{
    assert.equal(captured.ok,true,JSON.stringify(captured));assert.equal(captured.timing.inspection_handoff_reused,true);assert.equal(captured.timing.queue_seconds,0);
    assert.equal(m.state().acquired,1,'No second reservation or third position');assert.equal(m.api.pendingCaptureRails(),0);
    assert.equal(captured.request,m.d.capture);assert.deepEqual(JSON.parse(JSON.stringify(captured.source_fields)),m.fields);
    assert.ok(captured.captured_at<m.d.capture.expires_at);assert.ok(captured.timing.active_seconds<=30);
   }
   assert.equal(m.state().released,1);assert.equal(m.state().lease,null);assert.equal(m.state().tabs,0);assert.equal(m.state().attached,0);assert.equal(m.state().timers,0);
  }
  rows.push({name:item.name,ein:item.ein,original_gap_reproduced:true,same_position_transferred_once:true,source_fields_and_signed_deadline_unchanged:true});
 }
 if(process.env.CC_DC_HANDOFF_PROOF500)fs.writeFileSync(process.env.CC_DC_HANDOFF_PROOF500,JSON.stringify({passed:true,state:'DC',distinct_organizations:500,live_searches:0,modeled_interpretation_gap_ms:1000,handoff_max_ms:2000,active_capture_cap_ms:30000,original_signed90_seconds_unchanged:true,no_extra_slots_tabs_or_source_queries:true,rows},null,2));
});
test('500 organizations: another EIN/run/license/name/document/window/origin or extended deadline cannot consume a position',async()=>{
 for(const item of roster){
  const m=model(item),held={job:{},marker:'bound'};assert.equal(m.api.holdCaptureRail(m.d.inspect,sender,held),true);
  for(const [change,origin] of [[{ein:'999999999'},sender],[{run_id:'b'.repeat(32)},sender],[{identifier:'999999999999'},sender],[{name:'Different organization'},sender],[{issued_at:m.d.capture.issued_at-1},sender],[{expires_at:m.d.capture.expires_at+1},sender],[{deadline_schema:undefined},sender],[{}, {...sender,documentId:'other'}],[{}, {...sender,url:sender.url+'&other=1'}],[{}, {...sender,tab:{id:701,windowId:4}}],[{}, {...sender,tab:{id:700,windowId:5}}]]){
   assert.equal(await m.api.takeCaptureRail({...m.d.capture,...change},origin,new AbortController().signal),null);
   assert.equal(m.api.pendingCaptureRails(),1);
  }
  m.d.inspect.ein='999999999';m.d.inspect.targets[0].name='Changed after inspection';
  const good=await m.api.takeCaptureRail(m.d.capture,sender,new AbortController().signal);assert.equal(good,held);
  assert.equal(await m.api.takeCaptureRail(m.d.capture,sender,new AbortController().signal),null);assert.equal(m.api.pendingCaptureRails(),0);assert.equal(m.state().timers,0);
 }
});
test('500 organizations: absent capture, cancellation and late handoff release within two seconds; legacy and popup flows retain admission',async()=>{
 for(const item of roster){
  for(const mode of ['absent','cancelled']){
   const m=model(item);const held=await m.rail.acquire();assert.equal(m.api.holdCaptureRail(m.d.inspect,sender,held),true);
   if(mode==='cancelled'){const c=new AbortController();c.abort();assert.equal(await m.api.takeCaptureRail(m.d.capture,sender,c.signal),null);}
   else {await m.advance(2001);assert.equal(await m.api.takeCaptureRail(m.d.capture,sender,new AbortController().signal),null);}
   assert.equal(m.api.pendingCaptureRails(),0);assert.equal(m.state().released,1);assert.equal(m.state().timers,0);
  }
  const m=model(item),held={job:{}};assert.equal(m.api.holdCaptureRail({...m.d.inspect,operation:'discover'},sender,held),false);
  assert.equal(m.api.holdCaptureRail({...m.d.inspect,expires_at:(initial+7000)/1000},sender,held),false);
  assert.equal(m.api.pendingCaptureRails(),0);
  const popup=model(item,false,false);assert.equal(popup.api.holdCaptureRail(popup.d.inspect,sender,held),false);assert.equal(popup.api.pendingCaptureRails(),0);
 }
});
test('500 organizations: fresh origin navigation/movement and a stalled origin check release the held position without source work',async()=>{
 for(const item of roster){
  for(const change of [{url:'https://different.example/'},{windowId:5},null]){
   const m=model(item),held=await m.rail.acquire();assert.equal(m.api.holdCaptureRail(m.d.inspect,sender,held),true);
   if(change)m.changeOrigin(change);else m.blockOrigin();
   const pending=m.api.takeCaptureRail(m.d.capture,sender,new AbortController().signal);
   if(!change){await Promise.resolve();await m.advance(2001);}
   assert.equal(await pending,null);assert.equal(m.api.pendingCaptureRails(),0);assert.equal(m.state().released,1);
   assert.equal(m.state().timers,0);assert.equal(m.state().tabs,0);assert.equal(m.state().shot,0);
  }
 }
});

test('500 organizations: discovery-to-inspection position is bound to the same scope and releases on cancellation, absence or changed origin',async()=>{
 for(const item of roster){
  for(const mode of ['healthy','cancel','absent','origin']){
   const m=model(item),discover={...m.d.inspect,operation:'discover',terms:[item.name]};delete discover.targets;
   const held=await m.rail.acquire();assert.equal(m.api.holdCaptureRail(discover,sender,held),true);
   for(const patch of [{ein:'999999999'},{name:item.name+' other'},{run_id:'b'.repeat(32)},{expires_at:discover.expires_at+1}])
    assert.equal(await m.api.takeInspectionRail({...m.d.inspect,...patch},sender,new AbortController().signal),null);
   const controller=new AbortController();
   if(mode==='cancel')controller.abort();
   if(mode==='absent')await m.advance(2001);
   if(mode==='origin')m.changeOrigin({url:'https://different.example/'});
   const value=await m.api.takeInspectionRail(m.d.inspect,sender,controller.signal);
   if(mode==='healthy'){assert.equal(value,held);await m.rail.release(value);}else assert.equal(value,null);
   assert.equal(m.api.pendingCaptureRails(),0);assert.equal(m.state().released,1);assert.equal(m.state().timers,0);
  }
 }
});
