// Supplemental scheduler control: real recorded OK outcomes, synthetic RI job.
// No new independently evidenced organization is counted by this test.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const original=require('./fixtures/control-repairs-20261223/ok-recovery-outcomes.json')[0];
test('the assembled client releases the original backend slot while OK recovery is still pending',async()=>{
 const window={},published=[],polls=[];let lookups=0,release,retryStarted=false,retryPending=false,sawPendingAtBackendResult=false;
 const context={window,document:{documentElement:{dataset:{ccOkFirstPass:'1'}}},location:{origin:'https://charityclarity-final-four-29-2.onrender.com',search:''},
  crypto:{randomUUID:()=> 'local-progressive-control'},URL,URLSearchParams,AbortController,AbortSignal,performance,setTimeout,clearTimeout,
  fetch:async(url,request)=>{const payload=JSON.parse(request.body);if(payload.action==='start')return{ok:true,json:async()=>({token:'local-only',progressive_external_release:true})};
   assert.equal(payload.action,'poll');polls.push(payload);return{ok:true,json:async()=>({results:[{state:'RI',ein:original.first.ein,status:'Current',success:true}],finished:1})};}};
 vm.createContext(context);vm.runInContext(fs.readFileSync('web-staging/identity-review.js','utf8'),context);
 vm.runInContext(fs.readFileSync('deployment/post-run-recovery.js','utf8'),context);
 window.nativeReplay=async()=>{if(!lookups++)return structuredClone(original.first);retryStarted=true;retryPending=true;
  return new Promise(resolve=>{release=()=>{retryPending=false;resolve(structuredClone(original.next[0]));};});};
 let source=fs.readFileSync(process.env.CC_OK_ASSEMBLED,'utf8');const marker='  window.CCOptimized=Object.freeze({';
 assert.equal(source.split(marker).length,2);source=source.replace(marker,'  oklahomaLookup=window.nativeReplay;\n'+marker);vm.runInContext(source,context);
 const rows=await window.CCOptimized.run({apiBase:context.location.origin,name:original.organization.name,ein:original.first.ein,states:['OK','RI'],
  mode:'standard',credentials:{},signal:new AbortController().signal,externalLookup:()=>{throw Error('Wrong actor');},
  onResult:row=>{published.push(row);if(row.state==='RI'){sawPendingAtBackendResult=retryStarted&&retryPending;release?.();}}});
 assert.equal(polls[0].settled_count,1);assert.equal(sawPendingAtBackendResult,true);
 assert.equal(published.filter(r=>r.state==='OK').length,1);assert.equal(published[0].status,original.first.status);
 assert.equal(rows.find(r=>r.state==='OK').status,original.next[0].status);
 assert.equal(rows.find(r=>r.state==='OK').ok_automatic_recovery.phase,'complete');assert.equal(lookups,2);
});
