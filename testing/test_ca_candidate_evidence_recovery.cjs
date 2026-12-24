const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const cases=require('./fixtures/control-repairs-20261223/ca-candidate-evidence.json');
const code=fs.readFileSync('deployment/post-run-recovery.js','utf8');
function factory(source=code){return vm.runInNewContext(source+';createPostRunRecovery',{AbortController,performance,setTimeout,clearTimeout});}
function model(first,next,source=code){
 let current=first,calls=0;const events=[];
 const runner=factory(source)({lookup:async()=>{calls++;return next;},contains:r=>r===current,
  commit:(_,r)=>{current=r;},display(){},rowBusy(){},historyOnly:()=>false,statusLabel:r=>r.status,observe:e=>events.push(e)});
 return {runner,current:()=>current,calls:()=>calls,events};
}
for(const source of cases)test(source.name,async()=>{
 const first=structuredClone(source.first),next=structuredClone(source.next),preserved=structuredClone(first);
 first._request_id='original-request';preserved._request_id=first._request_id;
 const m=model(first,next);await m.runner.start([first],{mode:'standard'});
 assert.equal(m.calls(),1);assert.notEqual(m.current(),first);assert.equal(m.current().status,first.status);
 assert.equal(m.current().confirmation_required,true);assert.equal(m.current().identity_review,next.identity_review);
 assert.equal(m.current().identity_review_decision,undefined);assert.equal(m.current()._request_id,first._request_id);
 assert.ok(m.current().identity_review.candidates.every(c=>c.evidence_url&&!c.decision));
 assert.deepEqual(first,preserved);assert.equal(m.events[0].kind,'candidate-evidence');
 await m.runner.start([m.current()],{});assert.equal(m.calls(),1);
});
test('prior deployed build skips the demonstrated Northeast snapshot failure',async()=>{
 const prior=cp.execFileSync('git',['show','5efff6a8edd30b66ec76ebbcde3c899ad7022035:deployment/post-run-recovery.js'],{encoding:'utf8'});
 const {first,next}=structuredClone(cases[0]);const m=model(first,next,prior);
 await m.runner.start([first],{});assert.equal(m.calls(),0);assert.equal(m.current(),first);
});
test('a changed record, date, standing, identity or unsigned response cannot replace candidate evidence',async()=>{
 const mutations=[r=>r.ein='000000000',r=>r.state='MS',r=>r.status='Exempt',r=>r.renewal_date='2099-01-01',
  r=>r.confirmation_required=false,r=>r.identity_review.token='',r=>r.identity_review.candidates[0].identifier+='other',
  r=>r.identity_review.candidates[0].id+='other',r=>r.identity_review.candidates[0].name+='other',
  r=>r.identity_review.candidates[0].location='other',r=>r.identity_review.candidates[0].raw_status='Current',
  r=>r.identity_review.candidates[0].expiration='2099-01-01',r=>r.identity_review.candidates[0].decision='accept',
  r=>r.identity_review.candidates[0].evidence_url='https://untrusted.invalid/source.pdf'];
 for(const mutate of mutations){const {first,next}=structuredClone(cases[0]);mutate(next);
  const m=model(first,next);await m.runner.start([first],{});assert.equal(m.calls(),1);assert.equal(m.current(),first);}
});
test('existing decisions, final evidence and cancellation remain protected',async()=>{
 for(const mutate of [r=>r.identity_review_decision='accept',r=>r.identity_review_evidence_final=true,
  r=>r.identity_review.candidates[0].decision='reject',r=>r.identity_review.token='']){
  const {first,next}=structuredClone(cases[0]);mutate(first);const m=model(first,next);
  await m.runner.start([first],{});assert.equal(m.calls(),0);assert.equal(m.current(),first);
 }
 const {first,next}=structuredClone(cases[0]);let release,current=first;
 const runner=factory()({lookup:()=>new Promise(r=>{release=r;}),contains:r=>r===current,
  commit:(_,r)=>{current=r;},display(){},rowBusy(){},historyOnly:()=>false,statusLabel:r=>r.status,observe(){}});
 const job=runner.start([first],{});runner.stop('new run');release(next);await job;assert.equal(current,first);
});
