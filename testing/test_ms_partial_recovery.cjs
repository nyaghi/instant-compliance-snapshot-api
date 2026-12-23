// Real per-organization partial-denial traces; lookup transport is doubled.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),{test}=require('node:test');
const cases=JSON.parse(fs.readFileSync('testing/fixtures/ms-partial-recovery-20261223.json','utf8')).cases;
const code=fs.readFileSync(process.env.CC_RECOVERY_SOURCE||'deployment/post-run-recovery.js','utf8');
function harness(first,lookup){let current=first,calls=0,commits=0;const events=[];
 const factory=vm.runInNewContext(code+';createPostRunRecovery',{AbortController,performance,setTimeout(){throw Error('Partial denial must not queue another post-run retry');},clearTimeout});
 const manager=factory({lookup:async(...args)=>{calls++;return lookup(...args);},contains:r=>r===current,commit:(_,r)=>{current=r;commits++;},observe:e=>events.push(e),display(){},rowBusy(){},historyOnly:r=>r.status==='Not Registered',statusLabel:r=>r.status});
 return {manager,events,get calls(){return calls;},get commits(){return commits;},get current(){return current;}};
}
for(const c of cases)test('one fresh automatic recovery for original partial source denial '+c.ein,async()=>{
 const first=structuredClone(c.first),before=structuredClone(first),h=harness(first,async()=>structuredClone(c.next));
 await h.manager.start([first],{});assert.equal(h.calls,1);assert.equal(h.commits,1);assert.equal(h.current.status,c.next.status);assert.equal(h.events[0].outcome,'recovered');assert.deepEqual(first,before);
 for(const next of [first,{...first,reason_code:'MS_SEARCH_INTERRUPTED'},{...c.next,ein:'999999999'},{...c.next,state:'CA'}]){
  const f=harness(first,async()=>next);await f.manager.start([first],{});assert.equal(f.calls,1);assert.equal(f.commits,0);assert.equal(f.current,first);
 }
});
test('explicit cooldown, identity decisions, stop and manual overlap retain their guards',async()=>{
 const first=structuredClone(cases[0].first);
 for(const patch of [{reason_code:'MS_SEARCH_COOLDOWN'},{confirmation_required:true},{identity_review:{candidates:[{id:'original'}]}},{identity_review_decision:'accept'}]){
  const row={...first,...patch},h=harness(row,async()=>cases[0].next);await h.manager.start([row],{});assert.equal(h.calls,0);
 }
 let resolve;const h=harness(first,()=>new Promise(r=>{resolve=r;}));const done=h.manager.start([first],{});
 let manualCalls=0;const manual=h.manager.retryRow(first,()=>{manualCalls++;});
 const stopped=h.manager.stop('new run');resolve(cases[0].next);await Promise.all([done,manual,stopped]);
 assert.equal(h.calls,1);assert.equal(manualCalls,0);assert.equal(h.commits,0);assert.equal(h.current,first);
});
