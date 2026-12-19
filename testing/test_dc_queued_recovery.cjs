const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
const create=vm.runInNewContext(fs.readFileSync('deployment/post-run-recovery.js','utf8')+'\ncreatePostRunRecovery',{AbortController,performance,setTimeout,clearTimeout});
const pdf='/state-snapshots/'+'a'.repeat(64)+'.pdf';
function model(first,next){
 let row=first;const events=[];let calls=0;
 const runner=create({lookup:async()=>{calls++;return next;},contains:r=>r===row,commit:(_,n)=>{row=n;},display:()=>{},rowBusy:()=>{},historyOnly:()=>false,statusLabel:r=>r.status,observe:e=>events.push(e)});
 return {runner,events,row:()=>row,calls:()=>calls};
}
function failure(org){return {state:'DC',ein:org.ein,organization_name:org.name,status:'Unable to Confirm',success:false,reason_code:'DC_BOSS_SEARCH_INCOMPLETE',dc_discovery_source:'dc-boss-discovery-v1',_request_id:'original',reviewed_alternate_names:[org.name]};}
test('500 distinct DC queue deadlines automatically recover status or preserve a signed candidate and original evidence without accepting identity',async()=>{
 assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const org of roster){
  const first=failure(org);
  const review={scope:'this_snapshot',token:'controlled-signed-review',candidates:[{id:'one',identifier:'39807551',name:org.name,evidence_url:pdf}]};
  for(const next of [{...first,status:'Closed / Withdrawn / Canceled / Inactive',success:true,evidence_url:pdf},
    {...first,identity_review:review,search_history_url:'/state-evidence/'+'b'.repeat(64)+'/search-history.pdf'}]){
   const f=model(first,next);await f.runner.start([first],{});assert.equal(f.calls(),1);assert.notEqual(f.row(),first);
   assert.equal(f.row()._request_id,'original');assert.equal(f.events[0].outcome,next.identity_review?'identity_review':'recovered');
   if(next.identity_review){assert.equal(f.row().identity_review,review);assert.equal(f.row().identity_review_decision,undefined);assert.equal(f.row().identity_review.candidates[0].decision,undefined);}
   await f.runner.start([f.row()],{});assert.equal(f.calls(),1);
  }
  const bad={...first,identity_review:review};
  for(const patch of [{ein:'000000000'},{state:'MS'},{organization_name:org.name+' other'},
    {dc_discovery_source:'legacy'},{identity_review:{...review,token:''}},{identity_review:{...review,candidates:[]}}]){
   const f=model(first,{...bad,...patch});await f.runner.start([first],{});assert.equal(f.row(),first);
  }
  const terminal={...first,status:'Site Not Reachable',reason_code:'DC_BOSS_SOURCE_UNRESPONSIVE'};
  const f=model(terminal,{...first,success:true,status:'Current',evidence_url:pdf});await f.runner.start([terminal],{});assert.equal(f.calls(),0);
 }
});
