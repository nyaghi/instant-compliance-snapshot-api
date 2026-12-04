const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const registry=fs.readFileSync('deployment/staging_connector/registry-worker.js','utf8');
const worker=fs.readFileSync('deployment/staging_connector/worker.js','utf8');
const route='https://tncab.tnsos.gov/portal/registered-charities-search';
const roster=JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER,'utf8'));
assert.equal(new Set(roster.map(r=>r.ein)).size,100);
function event(){
 const listeners=new Set();
 return {addListener:f=>listeners.add(f),removeListener:f=>listeners.delete(f),
  fire:(...args)=>{for(const f of listeners)f(...args);},listeners};
}
function setup(id,tab){
 const updated=event(),removed=event(),owned=new Set([id]),deletions=[],timers=new Map();
 const ctx={chrome:{tabs:{get:async()=>tab,remove:async n=>deletions.push(n),onUpdated:updated,onRemoved:removed}},
  URL,Date,owned,P:{TRIAL_ORIGIN:'staging'},registryStart:()=>route,diagnostic(){},saveRuntime:async()=>{},
  setTimeout:(cb,ms)=>{const k=Symbol();timers.set(k,cb);return k;},clearTimeout:k=>timers.delete(k)};
 vm.createContext(ctx);
 vm.runInContext(registry.slice(registry.indexOf('async function registryTnFirstCommit('),registry.indexOf('async function registryNavigate('))+
  worker.slice(worker.indexOf('const ownedCleanupRetries ='),worker.indexOf('async function',worker.indexOf('async function removeOwned(')+10)),ctx);
 return {ctx,updated,removed,owned,deletions,timers,tab};
}
test('only an outstanding navigation to the official page receives one continuation',async()=>{
 for(const [i] of roster.entries()){
  for(const outcome of ['arrives','still pending','wrong route','owner lost']){
   const id=i+1,now=Date.now(),v=setup(id,{url:'',pendingUrl:outcome==='wrong route'?'https://example.org/':route});
   const job={tab:id};
   const pending=v.ctx.registryTnFirstCommit(job,route,now+45000,now+60000);
   await new Promise(setImmediate);
   if(outcome==='owner lost')v.owned.delete(id);
   const [timer,fire]=[...v.timers][0];v.timers.delete(timer);fire();
   if(outcome==='arrives'){
    v.updated.fire(id,{}, {url:route});assert.equal(await pending,now+60000);
   }else{
    if(outcome==='still pending')[...v.timers.values()].at(-1)();
    await assert.rejects(pending,/TAB_READY_TIMEOUT/);
   }
   assert.equal(v.updated.listeners.size+v.removed.listeners.size+v.timers.size,0);
  }
 }
});
test('real roster, bounded first commitment and ownership for each public lookup',async()=>{
 for(const [i] of roster.entries()){
  const id=i+1;
  for(const mode of ['committed','immediate','wrong route','closed','cancelled','missing event','lost ownership']){
   const v=setup(id,{url:mode==='immediate'?route:'',pendingUrl:route});
   const job={tab:id};const p=v.ctx.registryTnFirstCommit(job,route,Date.now()+45000);
   await Promise.resolve();await new Promise(setImmediate);
   if(mode==='committed'){v.updated.fire(id+1000,{}, {url:route});v.updated.fire(id,{}, {url:route});}
   if(mode==='missing event'){
    v.tab.url=route;
    const poll=[...v.timers.values()].at(-1);poll();
   }
   if(mode==='lost ownership'){v.owned.delete(id);v.updated.fire(id,{}, {url:route});}
   if(mode==='closed')v.removed.fire(id);
   if(mode==='cancelled'){job.closed=true;v.updated.fire(id,{}, {url:route});}
   if(mode==='wrong route'){v.updated.fire(id,{}, {url:'https://example.org/'});for(const cb of v.timers.values())cb();}
   if(['immediate','committed','missing event'].includes(mode))await p;else await assert.rejects(p,/TAB_READY_TIMEOUT/);
   assert.equal(v.updated.listeners.size+v.removed.listeners.size+v.timers.size,0);
  }
  for(const [patch,allowed,shouldRemove] of [
   [{},true,true],[{url:'about:blank'},true,true],[{pendingUrl:undefined},true,false],
   [{pendingUrl:'https://example.org'},true,false],[{active:true},true,false],[{},false,false],
   [{url:'https://example.org'},true,false],[{status:'complete'},true,false],
   [{url:route},true,true]
  ]){
   const v=setup(id,{url:'',pendingUrl:route,status:'loading',active:false,...patch});
   await v.ctx.removeOwned(id,false,allowed);
   assert.deepEqual(v.deletions,shouldRemove?[id]:[]);
   if(shouldRemove)assert.equal(v.owned.has(id),false);
  }
 }
});
const expiryOrderTest = async function() {
 for(const [i] of roster.entries()){
  for(const trigger of ['poll','updated']){
   const id=i+1, first=45000, final=60000, v=setup(id,{url:'',pendingUrl:route});
   let clock=0;v.ctx.Date={now:()=>clock};
   const pending=v.ctx.registryTnFirstCommit({tab:id},route,first,final);
   await new Promise(setImmediate);
   clock=first;
   if(trigger==='poll'){const [key,cb]=[...v.timers].at(-1);v.timers.delete(key);await cb();}
   else v.updated.fire(id,{},v.tab);
   clock=first+123;
   v.updated.fire(id,{}, {url:route});
   assert.equal(await pending,final);
   assert.equal(v.updated.listeners.size+v.removed.listeners.size+v.timers.size,0);
  }
 }
};
test('a Chrome poll or update at the initial deadline preserves the eligible navigation',expiryOrderTest);
test('a permanently pending source stops at the existing hard cap for either callback order',async()=>{
 for(const [i] of roster.entries()){
  for(const trigger of ['poll','updated']){
   const id=i+1,v=setup(id,{url:'',pendingUrl:route});
   let clock=0;v.ctx.Date={now:()=>clock};
   const pending=v.ctx.registryTnFirstCommit({tab:id},route,45000,60000);
   await new Promise(setImmediate);
   clock=45000;
   if(trigger==='updated')v.updated.fire(id,{},v.tab);
   else {const [k,f]=[...v.timers].at(-1);v.timers.delete(k);await f();}
   clock=60000;
   v.updated.fire(id,{}, {url:route});
   await assert.rejects(pending,/TAB_READY_TIMEOUT/);
   assert.equal(v.updated.listeners.size+v.removed.listeners.size+v.timers.size,0);
  }
 }
});
