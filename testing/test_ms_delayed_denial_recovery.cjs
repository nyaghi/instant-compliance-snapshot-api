const {test}=require('node:test'),fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const roster=JSON.parse(fs.readFileSync(process.env.CC_MS_ROSTER500,'utf8'));
assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
const source=fs.readFileSync(process.env.CC_RECOVERY_SOURCE||'deployment/post-run-recovery.js','utf8');
const masterRows=process.env.CC_MS_MASTER_PAYLOADS?new Map(JSON.parse(fs.readFileSync(process.env.CC_MS_MASTER_PAYLOADS,'utf8')).map(r=>[r.ein.replace(/\D/g,''),r])):null;
const origin='https://www.sos.ms.gov',pdf='/state-snapshots/'+'a'.repeat(64)+'.pdf';
function failure(org){const row=masterRows?.get(org.ein.replace(/\D/g,''));if(masterRows)assert(row);return {...(row||{state:'MS',ein:org.ein,organization_name:org.name,status:'Site Not Reachable',success:false,reason_code:'MS_SEARCH_ACCESS_DENIED',status_reason:'NY_CONNECTOR_MS_SEARCH_DENIED',source_availability:{schema:1,kind:'source_error',signal:'MS_SEARCH_ACCESS_DENIED',terminal:false}}),_request_id:'original',reviewed_alternate_names:org.aliases||[org.name]};}
function fixture(first,sequence){let now=0,serial=0,current=first;const timers=new Map(),calls=[],events=[],notices=[],busy=[];
 const create=vm.runInNewContext(source+'\ncreatePostRunRecovery',{AbortController,performance:{now:()=>now},setTimeout:(fn,ms)=>{assert(ms>0&&ms<=40000);timers.set(++serial,{fn,at:now+ms});return serial;},clearTimeout:id=>timers.delete(id)});
 let runner;runner=create({lookup:async(row,context,signal)=>{calls.push({row,at:now});return typeof sequence==='function'?sequence(calls.length,row,signal):sequence[Math.min(calls.length-1,sequence.length-1)];},contains:row=>row===current,commit:(_,next)=>{current=next;},observe:e=>events.push(e),display:s=>notices.push(s),rowBusy:(row,value)=>{assert.equal(runner.isRetrying(row),value);busy.push(value);},historyOnly:()=>false,statusLabel:r=>r.status});
 const tick=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
 const advance=async ms=>{now+=ms;for(const[id,t]of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await tick();};
 return {runner,calls,events,notices,busy,timers,tick,advance,current:()=>current,remove:()=>{current={...current};}};
}
test('500 distinct MS organizations: repeated initial denial gets one visible40s deferred automatic retry and recovers without manual action',async()=>{
 for(const org of roster){const first=failure(org),good={...first,status:'Exempt',success:true,reason_code:'',evidence_url:pdf,matched_registry_identifier:'observed-record'},f=fixture(first,[first,good]);const done=f.runner.start([first],{});await f.tick();
  assert.equal(f.calls.length,1);assert.equal(f.events[0].second_retry_queued,true);assert.equal(f.events[0].second_retry_delay_ms,40000);
  assert(f.notices.some(s=>s==='Waiting 40 seconds before retrying MS (2 of 2)…'));assert.equal(f.runner.isRetrying(first),true);
  await f.advance(39999);assert.equal(f.calls.length,1);await f.advance(1);await done;assert.equal(f.calls.length,2);assert.equal(f.calls[1].at,40000);
  assert.equal(f.current().status,'Exempt');assert.equal(f.current()._request_id,'original');assert.equal(f.current().evidence_url,pdf);assert.equal(f.current().reviewed_alternate_names,first.reviewed_alternate_names);
  assert.equal(f.events[1].retry_number,2);assert.equal(f.events[1].outcome,'recovered');assert.equal(f.timers.size,0);
 }
});
test('500 distinct MS inputs: successful and completed no-record first retry never wait; two failures stop at the existing two-retry cap',async()=>{
 for(const org of roster){const first=failure(org);
  for(const status of ['Current','Exempt','Not Registered']){const good={...first,status,success:true,reason_code:'',evidence_url:pdf},f=fixture(first,[good]);await f.runner.start([first],{});assert.equal(f.calls.length,1);assert.equal(f.timers.size,0);assert.equal(f.current().status,status);}
  const f=fixture(first,[first]);const done=f.runner.start([first],{});await f.tick();await f.advance(40000);await done;assert.equal(f.calls.length,2);assert.equal(f.current(),first);assert.equal(f.events[1].outcome,'unresolved');assert.equal(f.timers.size,0);
 }
});
test('cooldown,partial coverage,identity,wrong EIN/state,terminal or unbound denial cannot receive the new retry; other states retain their policy',async()=>{
 const first=failure(roster[0]);
 for(const patch of [{reason_code:'MS_SEARCH_COOLDOWN'},{reason_code:'MS_PARTIAL_SEARCH_DENIED'},{identity_review:{candidates:[{id:'x'}]}},{confirmation_required:true}]){
  const row={...first,...patch},f=fixture(row,[first]);await f.runner.start([row],{});assert.equal(f.calls.length,0);
 }
 for(const patch of [{reason_code:'MS_SEARCH_COOLDOWN'},{reason_code:'MS_PARTIAL_SEARCH_DENIED'},{identity_review:{candidates:[{id:'x'}]}},{confirmation_required:true},{ein:'000000000'},{state:'NC'},{source_availability:{...first.source_availability,terminal:true}},{source_availability:{...first.source_availability,signal:'OTHER'}},{source_availability:undefined}]){
  const f=fixture(first,[{...first,...patch}]);await f.runner.start([first],{});assert.equal(f.calls.length,1);assert.equal(f.timers.size,0);assert.equal(f.current(),first);
 }
 for(const state of ['NY','DC','NC','OK','GA','IL','AL','NV','CT','MI']){const row={...first,state},f=fixture(row,[row]);await f.runner.start([row],{});assert.equal(f.calls.length,1);assert.equal(f.timers.size,0);}
});
test('Stop, new run, replaced row and manual overlap during deferred retry cannot dispatch another request or commit late evidence',async()=>{
 for(const action of ['stop','new run','remove','manual']){const first=failure(roster[0]),good={...first,status:'Exempt',success:true,evidence_url:pdf},f=fixture(first,[first,good]);const done=f.runner.start([first],{});await f.tick();assert.equal(f.calls.length,1);
  if(action==='manual'){let manualCalls=0;const promise=f.runner.retryRow(first,()=>{manualCalls++;return good;});await f.advance(40000);await Promise.all([promise,done]);assert.equal(manualCalls,0);assert.equal(f.calls.length,2);}
  else{if(action==='remove')f.remove();else await f.runner.stop(action);await f.advance(40000);await done;assert.equal(f.calls.length,1);assert.notEqual(f.current().status,'Exempt');assert.equal(f.timers.size,0);}
 }
});
