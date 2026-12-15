const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const states=['AK','AR','CA','CO','CT','DC','FL','HI','KS','KY','LA','MA','MD','ME','MI','MN','NH','NJ','OH','OR','PA','RI','SC','VA','WA','WI','WV'];
const source=fs.readFileSync(process.env.CC_ADMISSION_SERVED_SOURCE,'utf8');
const roster=JSON.parse(fs.readFileSync(process.env.CC_ADMISSION_ROSTER500,'utf8'));
const observed=JSON.parse(fs.readFileSync('testing/fixtures/postrun-ct-admission-race-20261215.json','utf8'));
const window={__CCLabStateTrace:[]},origin='https://charityclarity-final-four-29-2.onrender.com';
let scenario;
const response=(data,status=200)=>({ok:status===200,status,json:async()=>data});
const context={window,location:{origin,href:origin+'/?collector_layout=duo',pathname:'/',search:'?collector_layout=duo'},
 URL,URLSearchParams,crypto,Date,AbortController,
 AbortSignal:{timeout:ms=>{scenario.timeouts.push(ms);return new AbortController().signal;},any:AbortSignal.any},
 performance:{now:()=>scenario.now},
 setTimeout:(fn,ms)=>setImmediate(()=>{scenario.delays.push(ms);scenario.now+=ms;
   if(scenario.kind==='cancel'){scenario.controller.abort(new Error('fixture cancellation'));return;}
   if(scenario.kind==='deadline')scenario.now=900000;
   fn();}),clearTimeout:clearImmediate,
 fetch:async(url,options)=>{
   assert.equal(url,origin+'/api/workflow');const p=JSON.parse(options.body);scenario.calls.push(p);
   if(p.action==='start'){
     scenario.ids.push(p.request_id);
     assert.equal(p.ein,scenario.item.ein);assert.equal(p.organization_name,scenario.item.name);
     assert.deepEqual(Array.from(p.alternate_names),scenario.item.aliases||[]);
     if(scenario.kind==='late'){scenario.now=900001;scenario.admitted++;return response({token:'owned-token'});}
     if(scenario.kind==='lost-ack'){
       if(scenario.ids.length===1)return response({code:'WORKFLOW_ADMISSION_BUSY'},409);
       if(scenario.ids.length===2){scenario.admitted++;throw new Error('lost acceptance response');}
       return response({token:'owned-token'});
     }
     if(scenario.kind==='error')return response({code:scenario.code},scenario.status);
     if(scenario.kind==='busy'||scenario.kind==='deadline'||scenario.kind==='cancel') {
       if(scenario.ids.length<=2)return response({code:'WORKFLOW_ADMISSION_BUSY'},409);
     }
     scenario.admitted++;return response({token:'owned-token'});
   }
   if(p.action==='cancel'){assert.equal(p.token,'owned-token');scenario.cancelled++;return response({ok:true});}
   if(p.action==='release-external')return response({ok:true});
   assert.equal(p.action,'poll');assert.equal(scenario.admitted,1);
   return response({finished:1,results:[{state:scenario.state,ein:scenario.item.ein,
     organization_name:scenario.item.name,status:scenario.resultStatus,success:true,
     evidence_url:'/state-snapshots/'+'a'.repeat(64)+'.pdf'}]});
 }};
vm.runInNewContext(source,context);
assert(window.CCOptimized);
async function run(item,state,kind='busy',extra={}) {
 scenario={item,state,kind,now:0,delays:[],calls:[],ids:[],timeouts:[],admitted:0,cancelled:0,
   controller:new AbortController(),resultStatus:'Current',...extra};window.__CCLabStateTrace=[];
 const s=scenario;
 try{s.result=await window.CCOptimized.run({apiBase:origin,name:item.name,ein:item.ein,states:[state],
   aliases:item.aliases||[],postRun:extra.postRun??true,credentials:{email:'fixture@compliance-express.com',device_id:'fixture-owner',admin_passcode:'fixture'},
   signal:s.controller.signal});}catch(e){s.error=e;}
 s.trace=window.__CCLabStateTrace;
 return s;
}
(async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(r=>r.ein)).size,500);
 if(process.env.CC_ADMISSION_EXPECT_BASELINE==='1') {
   const s=await run(roster[5],'CT');assert.equal(s.result[0].status,'Unable to Confirm');
   assert.equal(s.admitted,0);assert.equal(s.ids.length,2);assert.deepEqual(s.delays,[]);
   console.log('Baseline reproduced: two immediate busy starts, no admitted CT workflow, incomplete result.');return;
 }
 const counts=Object.fromEntries(states.map(s=>[s,0]));
 for(const item of roster)for(const state of states){
   const s=await run(item,state);
   assert.equal(s.error,undefined,String(s.error));assert.equal(s.result[0].status,'Current');
   assert.equal(s.admitted,1);assert.equal(s.ids.length,3);assert.equal(new Set(s.ids).size,1);
   assert.deepEqual(s.delays,[1000,1000]);assert.equal(s.trace.filter(e=>e.stage==='workflow admission waiting').length,1);
   assert.equal(s.trace.filter(e=>e.stage==='workflow admission completed').length,1);
   assert.equal(s.cancelled,0);counts[state]++;
 }
 const item=roster[5];
 for(const status of ['Exempt','Suspended','Delinquent','Not Registered']){
   const s=await run(item,'CT','busy',{resultStatus:status});assert.equal(s.result[0].status,status);
 }
 for(const status of [400,401,403,409,429,500,503]){
   const s=await run(item,'CT','error',{status,code:status===409?'DIFFERENT_CONFLICT':'WORKFLOW_ADMISSION_BUSY'});
   assert.equal(s.admitted,0);assert.equal(s.result[0].status,'Unable to Confirm');assert.deepEqual(s.delays,[]);
 }
 const ordinary=await run(item,'CT','busy',{postRun:false});assert.equal(ordinary.ids.length,2);
 assert.equal(ordinary.admitted,0);assert.deepEqual(ordinary.delays,[]);
 const lost=await run(item,'CT','lost-ack');assert.equal(lost.admitted,1);assert.equal(new Set(lost.ids).size,1);
 assert.equal(lost.result[0].status,'Current');
 const cancelled=await run(item,'CT','cancel');assert(cancelled.error);assert.equal(cancelled.ids.length,1);assert.equal(cancelled.admitted,0);
 const deadline=await run(item,'CT','deadline');assert.equal(deadline.ids.length,1);assert.equal(deadline.admitted,0);
 assert.equal(deadline.result[0].status,'Unable to Confirm');
 const late=await run(item,'CT','late');assert.equal(late.admitted,1);assert(late.cancelled>=1);
 assert.equal(late.result[0].status,'Unable to Confirm');
 // Replay the original lifecycle race, then two same-EIN backend recoveries.
 // The ordinary queue still admits one workflow at a time; the client waits.
 let clock=0,active=null;const admitted=[],byToken=new Map(),starts=new Map(),parallelWindow={__CCLabStateTrace:[]};
 const parallelContext={...context,window:parallelWindow,performance:{now:()=>clock},
   AbortSignal:{timeout:()=>new AbortController().signal,any:AbortSignal.any},
   setTimeout:(fn,ms)=>setImmediate(()=>{clock+=ms;fn();}),clearTimeout:clearImmediate,
   fetch:async(url,opts)=>{
     const p=JSON.parse(opts.body);
     if(p.action==='start'){
       const state=p.states[0];if(!starts.has(state))starts.set(state,[]);starts.get(state).push(p.request_id);
       if(clock<observed.original_parent_pending_ms||active&&active.request!==p.request_id)return response({code:'WORKFLOW_ADMISSION_BUSY'},409);
       assert(!active);active={state,request:p.request_id,polls:0};admitted.push(state);byToken.set(state,active);
       return response({token:state});
     }
     assert.equal(p.action,'poll');const row=byToken.get(p.token);assert(row);
     if(++row.polls===1)return response({finished:null,results:[]});
     assert.equal(active,row);active=null;
     return response({finished:1,results:[{state:row.state,ein:item.ein,status:row.state==='CT'?'Current':'Delinquent',success:true}]});
   }};
 vm.runInNewContext(source,parallelContext);
 const options={apiBase:origin,name:item.name,ein:item.ein,aliases:item.aliases||[],postRun:true,
   credentials:{email:'fixture@compliance-express.com',admin_passcode:'fixture',device_id:'fixture-owner'}};
 const together=await Promise.all(['CT','DC'].map(state=>parallelWindow.CCOptimized.run({...options,states:[state]})));
 assert.deepEqual(admitted.sort(),['CT','DC']);assert.equal(active,null);
 assert.equal(together[0][0].status,'Current');assert.equal(together[1][0].status,'Delinquent');
 for(const ids of starts.values())assert.equal(new Set(ids).size,1);
 const proof={passed:true,distinct_organizations_per_state:counts,controlled_admitted_workflows:500*states.length,
   repeated_source_workflows:0,live_searches:0,network_calls_are_modeled:true,
   same_request_identity:true,cancellation_preserved:true,original900second_allowance_includes_admission_wait:true,
   unknown_conflicts_and_auth_errors_not_retried:true,normal_firstpass_unchanged:true,
   original_parent_completion_and_concurrent_CT_DC_recovery_replayed:true};
 if(process.env.CC_ADMISSION_CLIENT_PROOF500)fs.writeFileSync(process.env.CC_ADMISSION_CLIENT_PROOF500,JSON.stringify(proof,null,2));
 console.log(JSON.stringify(proof));
})().catch(error=>{console.error(error);process.exitCode=1;});
