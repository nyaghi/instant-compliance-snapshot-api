const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto,path=require('node:path');
const [oldPath,newPath,rosterPath,proofPath]=process.argv.slice(2),old=fs.readFileSync(oldPath,'utf8'),fresh=fs.readFileSync(newPath,'utf8'),cases=JSON.parse(fs.readFileSync(rosterPath,'utf8'));
assert.equal(cases.length,500);assert.equal(new Set(cases.map(r=>r.ein)).size,500);
const worker=fs.readFileSync(path.resolve(__dirname,'../deployment/staging_connector/registry-worker.js'),'utf8');
const diagnosticSource=worker.slice(worker.indexOf('function registryNevadaDiagnostic('),worker.indexOf('async function registryNevadaExposeWindow('));
const messages=[];const job={registryState:'NV',tab:1,pending:'pending',closed:false};
vm.runInNewContext(diagnosticSource+"\nfor(const phase of ['visibility-snapshot-refused','foreground-changed','visibility-refused','visibility-activated'])registryNevadaDiagnostic(job,phase);",{P:{TRIAL_ORIGIN:true},owned:new Set([1]),job,post:(j,m)=>messages.push(m),wfReturn:(...args)=>args.at(-1)});
assert.equal(messages.length,4);assert.ok(messages.every(m=>m.progress&&!m.retrying));
async function check(source,item,state='NV'){
 let listener,searches=0,posts=[],progress=[];
 const caps=[...JSON.parse(source.match(/response\?\.ok && (\[[^\]]+\])/)[1]),'il-ga-public-dom-v1','il-ga-complete-search-v2','il-session-reuse-v1','il-large-pages-v1','final-four-public-v1','nc-selected-history-v1','il-dom-events-v1','ga-exempt-record-v1','ga-legacy-rows-v1'];
 const window={addEventListener:(type,fn)=>{if(type==='message')listener=fn;},postMessage:m=>{
  const respond=r=>listener({source:window,origin,data:{...m,...r,direction:'response',il_transport:{protocol:'il-bound-replies-v1',extension_id:'a'.repeat(32),lookup_id:m.lookup_id||null}}});
  queueMicrotask(()=>{
   if(m.action==='ping')return respond({ok:true,version:'0.6.135',capabilities:caps});
   if(m.action==='search'){
    searches++;
    for(const update of messages)respond({...update,id:m.id});
    respond({progress:true,retrying:true});
    respond({progress:true,nv_diagnostic:{phase:'visibility-activated'},retrying:true});
    respond({progress:true,reconnecting:true,nv_diagnostic:{phase:'visibility-activated'}});
    respond({progress:true,recovering:true,nv_diagnostic:{phase:'visibility-activated'}});
    return respond({ok:true,evidence:{state,complete:true,rows:[],query:m.query}});
   }
   respond({ok:true,cleanup_complete:true});
  });
 }};
 const origin='https://charityclarity-final-four-29-2.onrender.com';
 const ctx={window,location:{origin,pathname:'/',search:''},document:{visibilityState:'visible',querySelector:()=>null,getElementById:()=>null},
 crypto,URLSearchParams,AbortSignal,Date,setTimeout,clearTimeout,fetch:async(url,options)=>{
  assert.ok(url.startsWith(origin+'/'));const data=JSON.parse(options.body);posts.push(data.action);
  const result=data.action==='start'?{phase:'search',query:{state,operation:'search',name:item.name},query_id:'pending',check_token:'fixture',lookup_remaining_ms:300000}
   :{phase:'complete',result:{state,ein:item.ein,organization_name:item.name,status:'Not Registered',success:true}};
  return {ok:true,status:200,json:async()=>result};}};
 vm.runInNewContext(source,ctx);
 const result=await window.CCNYConnector.lookup({state,organization_name:item.name,ein:item.ein,email:'fixture@example.invalid',admin_passcode:'fixture',device_id:'fixture',onProgress:s=>progress.push(s)});
 assert.equal(searches,1,JSON.stringify({state,result,posts}));assert.deepEqual(posts,['start','advance','cancel']);assert.equal(result.status,'Not Registered');
 return {progress,result:JSON.parse(JSON.stringify(result)),posts,searches};
}
(async()=>{const rows=[];let unchanged=0;
 for(const item of cases){
  const before=await check(old,item),after=await check(fresh,item);
  assert.equal(before.progress.filter(s=>s==='Nevada: the registry requested a pause. Retrying automatically.').length,6);
  assert.equal(after.progress.filter(s=>s==='Nevada: the registry requested a pause. Retrying automatically.').length,2);
  assert.equal(after.progress.filter(s=>s==='Nevada: checking the registry.').length,5); // admission + four diagnostics
  assert.deepEqual(after.result,before.result);assert.deepEqual(after.posts,before.posts);
  for(const state of ['NY','IL','GA','AL','NC','TN','NM','MS']){assert.deepEqual(await check(fresh,item,state),await check(old,item,state));unchanged++;}
  rows.push({ein:item.ein,normal_diagnostics:4,false_pause_messages_removed:4,actual_retry_messages_preserved:2,searches:1});
 }
 if(proofPath)fs.writeFileSync(proofPath,JSON.stringify({passed:true,state:'NV',distinct_organizations:500,live_searches:0,actual_worker_diagnostic_messages:4,actual_retry_and_reconnect_preserved:true,other_state_workflows_unchanged:unchanged,source_searches_and_API_advances_unchanged:true,rows},null,2));
 console.log(`500 NV organizations: false pause messages reproduced and removed; actual retries/reconnections preserved; ${unchanged} other-state workflows unchanged.`);
})().catch(e=>{console.error(e);process.exitCode=1;});
