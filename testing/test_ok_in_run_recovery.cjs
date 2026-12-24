const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const cases=require('./fixtures/control-repairs-20261223/ok-recovery-outcomes.json');
function setup(){
 const context={AbortController,AbortSignal,performance,setTimeout,clearTimeout};
 vm.createContext(context);
 vm.runInContext(fs.readFileSync('deployment/post-run-recovery.js','utf8')+'\n'+fs.readFileSync('deployment/ok-in-run-recovery.js','utf8')+';this.factory=createPostRunRecovery;',context);
 return context;
}
for(const source of cases)test('existing recovery starts while other states are unfinished: '+source.organization.name,async()=>{
 const ctx=setup(),{first,next}=structuredClone(source);let calls=0,otherFinished=false;const events=[];
 const result=await ctx.recoverOklahomaInRun({first,lookup:async(row,signal,final)=>{
  assert.equal(otherFinished,false);assert.equal(signal.aborted,false);assert.equal(final,calls===1);
  return next[Math.min(calls++,next.length-1)];},statusLabel:r=>r.status,historyOnly:r=>r.status==='Not Registered',trace:(stage,detail)=>events.push({stage,...detail})});
 assert.equal(result.ok_automatic_recovery.phase,'complete');assert.equal(calls,source.next.length);
 assert.equal(result.status,source.next.at(-1).status);assert.equal(result.ein,first.ein);
 assert.equal(result.ok_automatic_recovery.first_status,first.status);
 assert.equal(result.ok_automatic_recovery.attempts.length,calls);
 assert.ok(events.some(e=>e.stage==='Oklahoma first pass before recovery'));
 const after=ctx.factory({lookup:()=>{throw Error('No second post-run recovery batch');},contains:()=>true,commit(){},display(){},rowBusy(){},historyOnly:()=>false,statusLabel:r=>r.status,observe(){}});
 await after.start([result],{});otherFinished=true;
});
test('identity decisions, successful results and other states do not start early recovery',async()=>{
 const ctx=setup();
 for(const change of [{state:'CA'},{success:true},{confirmation_required:true},{identity_review:{candidates:[{id:'record'}]}},
  {identity_review_decision:'accept'},{ok_automatic_recovery:{schema:1,phase:'complete'}}]){
  const first={...structuredClone(cases[0].first),...change};
  assert.equal(await ctx.recoverOklahomaInRun({first,lookup:()=>{throw Error('Protected result');}}),first);
 }
});
test('stopping the main run aborts the same active retry and cannot publish late data',async()=>{
 const ctx=setup(),controller=new AbortController();let release,seenSignal;
 const job=ctx.recoverOklahomaInRun({first:structuredClone(cases[0].first),signal:controller.signal,
  lookup:(_,signal)=>{seenSignal=signal;return new Promise(r=>{release=r;});},statusLabel:r=>r.status,historyOnly:()=>false});
 controller.abort();assert.equal(seenSignal.aborted,true);release(cases[0].next[0]);await assert.rejects(job);
});
