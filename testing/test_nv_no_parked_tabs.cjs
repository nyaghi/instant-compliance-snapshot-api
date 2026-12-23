// Execute the real cleanup functions. Synthetic lifecycle controls add no organizations.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const candidate=fs.readFileSync('deployment/staging_connector/worker.js','utf8');
const baseline=cp.execFileSync('git',['show','99a61b1:deployment/staging_connector/worker.js'],{encoding:'utf8'});
const sourceUrl='https://orion.nv.gov/portal/public/#/public/nvsos/en/CaseXscreen?screen=external-GenericFilingsSearch&tabRoute=business';
function scenario(code=candidate,{retryRemoval=false,repurposed=false}={}){
 const tabs=new Map([[1,{id:1,url:'https://charityclarity-final-four-29-2.onrender.com/'}],[17,{id:17,url:repurposed?'https://example.org/':sourceUrl,active:true}],[99,{id:99,url:sourceUrl,active:true}]]);
 const removed=[],alarms=[],messages=[],owned=new Set([17]),lanes=new Map();let removals=0;
 const job={tab:17,registryState:'NV',closed:false,pending:null,lastResponse:{ok:true},finalFourSearchComplete:true,nvDocument:'native-document',sender:{tab:{id:1},documentId:'origin-document'},port:{disconnect(){}}};lanes.set('NV',job);
 const c=vm.createContext({URL,Date,Promise,Map,Set,P:{TRIAL_ORIGIN:'https://charityclarity-final-four-29-2.onrender.com',NY:'https://charities-search.ag.ny.gov'},
  owned,nvIdle:null,queue:[],activeLanes:lanes,laneStarts:new Map(),PACE_MS:3000,trialAlIdle:null,trialTnIdle:null,trialNyIdle:null,
  chrome:{tabs:{get:async id=>{if(!tabs.has(id))throw Error('No tab with id');return tabs.get(id);},remove:async id=>{removals++;if(retryRemoval&&removals===1)throw Error('Chrome acknowledgement delayed');tabs.delete(id);removed.push(id);}},alarms:{create:async(name,options)=>alarms.push({name,options})}},
  nvIdleAlarm:'nv-owned-page-expiry',discardNvIdle:async()=>{},auroraBackgroundTrial:()=>true,
  wfAwait:(_job,_label,fn)=>fn(),wfReturn:(_job,_label,value)=>value,registryNevadaBackgroundEnd:async()=>{},registryRestoreNevadaVisibility:async()=>{},
  registryStart:()=>sourceUrl,isActive:j=>lanes.get(j.registryState)===j,holdTnPosition:()=>{},post:(_job,m)=>messages.push(m),diagnostic:()=>{},
  saveRuntime:async()=>{},notifyQueue:()=>{},pump:()=>{},allJobs:()=>[],nap:()=>Promise.resolve(),
  setTimeout:(fn,ms)=>setTimeout(fn,ms===1000?5:ms),clearTimeout});
 vm.runInContext(code.slice(code.indexOf('const ownedCleanupRetries ='),code.indexOf('const boot =')),c);
 vm.runInContext(code.slice(code.indexOf('async function close('),code.indexOf('async function lookupTab(')),c);
 return {c,job,tabs,removed,alarms,messages,owned,get removals(){return removals;},bootSweep(){c.previous={ownedTabs:[17],nvIdle:{id:17,expiresAt:Date.now()+900000}};owned.clear();vm.runInContext('async function sweep(){'+code.slice(code.indexOf('  for (const id of previous?.ownedTabs'),code.indexOf('  if (repair.phase === "repairing")'))+'}',c);return c.sweep();}};
}
test('previous successful completion parked the source; candidate closes it even when selected in its window',async()=>{
 const before=scenario(baseline);await before.c.close(before.job,null,'finished');assert.ok(before.tabs.has(17));assert.equal(before.alarms.length,1);
 const after=scenario();await after.c.close(after.job,null,'finished');assert.ok(!after.tabs.has(17));assert.equal(after.alarms.length,0);assert.equal(after.c.nvIdle,null);
 assert.ok(after.tabs.has(1)&&after.tabs.has(99));assert.equal(after.messages.at(-1).cleanup_complete,true);
});
test('failure and cancellation close only the owned source tab',async()=>{
 for(const reason of ['NY_CONNECTOR_REGISTRY_NV_SEARCH_SOURCE_ERROR','NY_CONNECTOR_INTERRUPTED']){
  const h=scenario();await h.c.close(h.job,reason);assert.deepEqual(h.removed,[17]);assert.ok(h.tabs.has(1)&&h.tabs.has(99));
 }
});
test('late creation is awaited and Chrome removal acknowledgement is required',async()=>{
 const h=scenario(candidate,{retryRemoval:true});let release;
 h.job.creating=new Promise(resolve=>{release=resolve;});
 const closing=h.c.close(h.job,null,'finished');await new Promise(resolve=>setImmediate(resolve));assert.equal(h.removals,0);
 release();await closing;assert.ok(h.removals>=2);assert.ok(!h.tabs.has(17));assert.equal(h.messages.at(-1).cleanup_complete,true);
});
test('startup closes a prior parked owned source, preserving unrelated manual pages',async()=>{
 const h=scenario();await h.bootSweep();assert.deepEqual(h.removed,[17]);assert.ok(h.tabs.has(99));
});
test('an owned tab repurposed outside the source is preserved',async()=>{
 const h=scenario(candidate,{repurposed:true});await h.c.close(h.job,null,'finished');assert.ok(h.tabs.has(17)&&h.tabs.has(99));assert.equal(h.owned.size,0);
});
