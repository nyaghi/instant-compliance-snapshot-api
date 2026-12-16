const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process'),path=require('node:path');
const {run,roster,candidate}=require('./test_ok_accepted_final_response.cjs');
const root=path.join(__dirname,'..');
const old=cp.execFileSync('git',['show','b074ddd:deployment/staging_connector/ok-first-pass-worker.js'],{cwd:root,encoding:'utf8',env:{...process.env,GIT_CONFIG_COUNT:'0'}});
// The first-page timings and second refusal are recorded in live-zc/01.
// Its later clearing/third-page arrival are explicit controlled conditions,
// not claims about the unseen original response after its tab was closed.
const profile={ready:[2783,19222,40200],retry:[14471,36000,44500],read:[17078,38800,47200]};
const rows=[];
test('500 distinct organizations retain the completed first page through a longer second source verification',async()=>{
 assert.equal(new Set(roster.map(r=>r.ein)).size,roster.length);
 for(const org of roster){
  const before=await run(old,org,'viola','negative',{sourceWait:true,profile});
  const after=await run(candidate,org,'viola','negative',{sourceWait:true,profile});
  assert.equal(before.result.phase,'source-unavailable');assert.equal(before.elapsed,33000);assert.equal(before.submits,2);assert.equal(before.retries,1);
  assert.equal(after.result.phase,'complete');assert.equal(after.result.receipts.length,3);assert.equal(after.submits,3);assert.equal(after.retries,3);
  assert.equal(after.closed,1);assert.ok(after.elapsed>=47200&&after.elapsed<60000);
  assert.equal(after.result.firstSearch.following[0].sourcePauseReadUntil,1797440060000);
  rows.push({ein:org.ein,name:org.name,before_ms:before.elapsed,after_ms:after.elapsed,distinct_terms:3,completed_queries_replayed:0});
 }
 if(process.env.CC_OK_SOURCE_WAIT_PROOF)fs.writeFileSync(process.env.CC_OK_SOURCE_WAIT_PROOF,JSON.stringify({passed:true,state:'OK',distinct_organizations:roster.length,live_searches:0,kind:'actual worker, paired controlled source pause contracts',rows},null,2));
});
test('legacy callers, unproved refusal and accepted submissions keep the existing deadlines',async()=>{
 for(const org of roster){
  const legacy=await run(candidate,org,'viola','negative',{profile});assert.equal(legacy.elapsed,33000);assert.notEqual(legacy.result.phase,'complete');
  const initial=await run(candidate,org,'viola','negative',{sourceWait:true,profile:{...profile,retry:[45000,50000,55000]}});
  assert.equal(initial.result.phase,'source-unavailable');assert.ok(initial.elapsed<=33000);
  for(const mode of ['source-no-refusal','source-no-cancel','source-accepted','four-terms']){
   const x=await run(candidate,org,'viola',mode,{profile,sourceWait:true});
   assert.notEqual(x.result.phase,'complete',mode);assert.ok(x.elapsed<=33000,mode);
   assert.equal(x.result.firstSearch?.following?.[0]?.sourcePauseReadUntil,undefined);
  }
 }
});
test('the bridge requires both the worker acknowledgement and the new client request',async()=>{
 const bridge=fs.readFileSync(path.join(root,'browser-connector/ok-recovery-bridge.js'),'utf8');
 const origin='https://charityclarity-final-four-29-2.onrender.com';
 for(const acknowledged of [false,true])for(const requested of [false,true]){
  const listeners=[],sent=[],frame={},document={documentElement:{dataset:{}}};
  const window={addEventListener:(_,fn)=>listeners.push(fn),postMessage(){}};
  vm.runInNewContext(bridge,{window,document,location:{origin},self:frame,top:frame,chrome:{runtime:{id:'extension',onMessage:{addListener(){}},sendMessage:async m=>{
   if(m.action==='ok-source-wait-capability')return acknowledged?{ok:true,capability:'bounded-source-wait-v1'}:undefined;
   if(m.action==='ok-final-response-capability')return {ok:true,capability:'accepted-final-response-v1'};
   sent.push(m);return {phase:'complete'};
  }}}});
  await new Promise(resolve=>setImmediate(resolve));
  await listeners[0]({source:window,origin,data:{channel:'cc-ok-first-request',callId:'call',id:'request',command:'start',
   ...(requested?{sourceWait:'bounded-source-wait-v1'}:{})}});
  assert.equal(sent.length,1);assert.equal(sent[0].sourceWait,acknowledged&&requested?'bounded-source-wait-v1':undefined);
  assert.equal(document.documentElement.dataset.ccOkSourceWait,acknowledged?'1':undefined);
 }
});
test('persistent verification and late results stay incomplete at the fixed source cap; stop still cancels',async()=>{
 for(const org of roster)for(const mode of ['source-persistent','source-too-late','source-cancel']){
  const x=await run(candidate,org,'viola',mode,{profile,sourceWait:true});
  assert.notEqual(x.result.phase,'complete',mode);assert.equal(x.captures,0);assert.ok(x.elapsed<=60000,mode);
  if(mode==='source-persistent')assert.equal(x.elapsed,60000);
  if(mode==='source-cancel'){assert.match(x.result.error,/stopped/);assert.ok(x.elapsed>=34000);}
 }
});
test('a late selected filing retains its identity guards and original detail/verification allowances',async()=>{
 for(const org of roster)for(const mode of ['source-positive','source-detail-delay','source-detail-verification','source-wrong-detail']){
  const x=await run(candidate,org,'viola',mode,{profile,sourceWait:true});
  if(mode==='source-wrong-detail'){assert.match(x.result.error,/differs/);assert.equal(x.captures,0);}
  else {assert.equal(x.result.phase,'detail',JSON.stringify(x));assert.equal(x.captures,1);assert.equal(x.result.detail.name,org.name);}
  assert.equal(x.submits,3);assert.equal(x.retries,3);assert.ok(x.elapsed<90000);
 }
});
test('only the acknowledged new start uses 65 seconds; selected detail remains capped at 90 seconds',async()=>{
 const ui=fs.readFileSync(path.join(root,'deployment/ok-first-pass-ui.js'),'utf8');
 const origin='https://charityclarity-final-four-29-2.onrender.com';
 for(const marker of [undefined,'0','true','1'])for(const command of ['start','resume','selected-detail']){
  let receive,clock=0;const timers=[],packets=[];
  const window={addEventListener:(_,fn)=>{receive=fn;},removeEventListener(){},postMessage(m){packets.push(m);
   if(command==='start'&&marker==='1'){
    clock=59000;receive({source:window,origin,data:{channel:'cc-ok-filing-opened',callId:m.callId,filing:'123'}});
    clock=59001;receive({source:window,origin,data:{channel:'cc-ok-filing-opened',callId:m.callId,filing:'123'}});
   }
   receive({source:window,origin,data:{channel:'cc-ok-first-response',callId:m.callId,response:{phase:'complete'}}});
  }};
  const ctx={window,document:{documentElement:{dataset:{ccOkAcceptedFinal:'1',ccOkSourceWait:marker}}},location:{origin},
   crypto:{randomUUID:()=> 'id'},performance:{now:()=>clock},setTimeout:(_,ms)=>{timers.push(ms);return 1;},clearTimeout(){}};
  vm.runInNewContext(ui,ctx);await ctx.oklahomaMessage(command,{id:'run'});
  assert.deepEqual(timers,command==='start'&&marker==='1'?[65000,30000]:[command==='start'?40000:35000]);
  assert.equal(packets[0].sourceWait,command==='start'&&marker==='1'?'bounded-source-wait-v1':undefined);
 }
});
