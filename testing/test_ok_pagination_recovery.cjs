// Supplemental recovery-contract controls. These are not additional source organizations.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const load=()=>{
 const context={AbortController,performance,setTimeout,clearTimeout};
 return vm.runInNewContext(fs.readFileSync('deployment/post-run-recovery.js','utf8')+'\ncreatePostRunRecovery',context);
};
const history='/state-evidence/'+'a'.repeat(64)+'/search-history.pdf';
const first={state:'OK',ein:'131879954',organization_name:'Andrew W. Mellon Foundation',
 status:'Site Not Reachable',success:false,reason_code:'OK_SEARCH_INCOMPLETE',_request_id:'first'};
const next={...first,status:'Unable to Confirm',reason_code:'OK_SEARCH_RESULTS_INCOMPLETE',
 status_reason:'OK_SEARCH_RESULTS_INCOMPLETE',comments:'Oklahoma returned additional result pages that were not checked.',search_history_url:history};
async function run(fresh,options={}){
 let row=first,calls=0,audit;
 const recovery=load()({lookup:async()=>{calls++;if(options.cancel)recovery.stop('stopped');return fresh;},
  contains:r=>!options.removed&&r===row,commit:(_,value)=>{row=value;},display(){},rowBusy(){},
  statusLabel:r=>r.status,historyOnly:()=>false,observe:value=>{audit=value;}});
 await recovery.start([first],{});return{row,calls,audit};
}
test('retain newly reached incomplete search rather than a stale source outage',async()=>{
 const result=await run(next);assert.equal(result.row.status,'Unable to Confirm');
 assert.equal(result.row.reason_code,'OK_SEARCH_RESULTS_INCOMPLETE');
 assert.equal(result.row.search_history_url,history);assert.equal(result.row._request_id,'first');
 assert.equal(result.calls,1);assert.equal(result.audit.outcome,'search_incomplete');
});
test('fresh incomplete receipt cannot cross identity, evidence, result or cancellation boundaries',async()=>{
 const changes=[{state:'NC'},{ein:'000000001'},{success:true},{reason_code:'OTHER'},
  {status:'Not Registered'},{comments:''},{search_history_url:''},{evidence_bundle_url:'/foreign.zip'},
  {confirmation_required:true},{identity_review:{candidates:[{}]}},
  {matched_registry_identifier:'123'},{matched_registry_name:'other'},
  {evidence_url:'/state-snapshots/'+'b'.repeat(64)+'.pdf'}];
 for(const change of changes){const result=await run({...next,...change});assert.equal(result.row,first,JSON.stringify(change));}
 for(const option of [{cancel:true},{removed:true}])assert.equal((await run(next,option)).row,first);
});
