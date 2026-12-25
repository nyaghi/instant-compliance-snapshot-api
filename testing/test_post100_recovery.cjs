// Recorded Arkansas retry, plus supplemental cancellation/identity guards.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const rows=JSON.parse(fs.readFileSync('testing/fixtures/post100-20261224/source-failures.json','utf8')).find(c=>c.state==='AR').rows;
const win={};vm.runInNewContext(fs.readFileSync('web-staging/identity-review.js','utf8'),{window:win});
const load=source=>vm.runInNewContext(source+'\ncreatePostRunRecovery',{AbortController,performance,setTimeout,clearTimeout});
const prior=load(cp.execFileSync('git',['show','ce001f7:deployment/post-run-recovery.js'],{encoding:'utf8'}));
const candidate=load(fs.readFileSync('deployment/post-run-recovery.js','utf8'));
async function run(create,change={},options={}) {
 const records=options.records||rows;
 const first=structuredClone(records[0]),next={...structuredClone(records.at(-1)),...change};let current=first,calls=0;const audits=[];
 let recovery;recovery=create({lookup:async()=>{calls++;if(options.cancel)recovery.stop('new run');return next;},contains:row=>current===row,
 commit:(row,value)=>{assert.equal(row,current);current=value;},display(){},rowBusy(){},observe:r=>audits.push(r),
 historyOnly:win.CCIdentityReview.usesSearchHistoryOnly,statusLabel:win.CCIdentityReview.statusLabel});
 await recovery.start([first],{});return {first,next,current,calls,audits};
}
test('actual AR source block replaces generic review while retaining first-attempt evidence',async()=>{
 const old=await run(prior),fixed=await run(candidate);
 assert.equal(old.current,old.first);assert.equal(fixed.calls,old.calls);assert.equal(fixed.current.status,'Site Not Reachable');
 assert.equal(win.CCIdentityReview.statusLabel(fixed.current),'Site Not Reachable');
 assert.equal(fixed.current.search_history_url,fixed.first.search_history_url);assert.equal(fixed.audits[0].outcome,'source_unavailable');
});
test('source classification cannot override identity, foreign results or cancellation',async()=>{
 for(const change of [{state:'PA'},{ein:'000000000'},{success:true},{source_availability:{}},
   {matched_registry_identifier:'other'},{matched_registry_name:'other'},{confirmation_required:true},
   {identity_review:{candidates:[{identifier:'other'}]}},{comments:''}]) {
   const old=await run(prior,change),fixed=await run(candidate,change);assert.deepEqual(fixed.current,old.current);
 }
 const stopped=await run(candidate,{}, {cancel:true});assert.equal(stopped.current,stopped.first);
});

test('recorded live AR unavailable form keeps its master source classification after recovery',async()=>{
 const raw=JSON.parse(fs.readFileSync('testing/fixtures/ar-form-readiness-20261225/hall-live-first-recovery.json','utf8'));
 assert.equal(raw[0].status,'Site Not Reachable');assert.equal(raw[0].source_availability,undefined);
 const derived=JSON.parse(cp.execFileSync('python',['-c',
  "import json; from deployment.source_availability import apply; d=json.load(open('testing/fixtures/ar-form-readiness-20261225/hall-live-first-recovery.json')); r=d[-1]; r['status_reason']='AR_INITIAL_SOURCE_UNREACHABLE'; print(json.dumps(apply(r)))"],{encoding:'utf8'}));
 assert.equal(derived.source_availability.signal,'AR_INITIAL_SOURCE_UNREACHABLE');
 const before=load(cp.execFileSync('git',['show','86e5039:deployment/post-run-recovery.js'],{encoding:'utf8'}));
 const old=await run(before,{}, {records:[raw[0],derived]}),fixed=await run(candidate,{}, {records:[raw[0],derived]});
 assert.equal(old.current,old.first);assert.equal(fixed.current.status,'Site Not Reachable');
 assert.equal(win.CCIdentityReview.statusLabel(fixed.current),'Site Not Reachable');assert.equal(fixed.calls,1);assert.equal(fixed.audits[0].outcome,'source_unavailable');
 for(const change of [{ein:'000000000'},{confirmation_required:true},{matched_registry_name:'another entity'},{identity_review:{candidates:[{name:'another entity'}]}}]){
  const guarded=await run(candidate,change,{records:[raw[0],derived]});assert.equal(guarded.current,guarded.first);
 }
});
test('recorded PA transport failure uses the master classification in automatic recovery',async()=>{
 const recorded=JSON.parse(fs.readFileSync('testing/fixtures/post100-20261224/source-failures.json','utf8')).find(c=>c.state==='PA').rows;
 const derived=JSON.parse(cp.execFileSync('python',['-c',
  "import json; from deployment.source_availability import apply; d=json.load(open('testing/fixtures/post100-20261224/source-failures.json')); print(json.dumps(apply(next(c for c in d if c['state']=='PA')['rows'][-1])))"],{encoding:'utf8'}));
 const records=[recorded[0],derived];
 const old=await run(prior,{}, {records}),fixed=await run(candidate,{}, {records});
 assert.equal(old.current,old.first);assert.equal(fixed.calls,old.calls);
 assert.equal(fixed.current.status,'Site Not Reachable');
 assert.equal(fixed.current.source_availability.signal,'PA_SOURCE_TRANSPORT_FAILED');
 assert.equal(fixed.audits[0].outcome,'source_unavailable');
 const stopped=await run(candidate,{}, {records,cancel:true});assert.equal(stopped.current,stopped.first);
});
test('two independent historical PA timeouts retain their original source facts through recovery',async()=>{
 const root='testing/fixtures/post100-pa-denial-20261225/';
 const receipts=JSON.parse(fs.readFileSync(root+'historical-transport-receipts.json','utf8'));
 assert.equal(new Set(receipts.map(c=>c.ein)).size,2);
 for(const receipt of receipts){
  const row=JSON.parse(fs.readFileSync(root+receipt.file,'utf8'));
  const derived=JSON.parse(cp.execFileSync('python',['-c',
   "import json,sys; from deployment.source_availability import apply; print(json.dumps(apply(json.load(open(sys.argv[1])))))",root+receipt.file],{encoding:'utf8'}));
  const records=[row,derived];
  const old=await run(prior,{}, {records}),fixed=await run(candidate,{}, {records});
  assert.equal(old.current,old.first);assert.equal(fixed.calls,old.calls);
  assert.equal(fixed.current.status,'Site Not Reachable');
  assert.equal(fixed.current.source_availability.signal,'PA_SOURCE_TRANSPORT_FAILED');
  assert.equal(fixed.current.ein,row.ein);assert.deepEqual(fixed.current.source_attempts,row.source_attempts);
  assert.equal(fixed.audits[0].outcome,'source_unavailable');
 }
});
