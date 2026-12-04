const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');

const folder = path.join(__dirname, '../deployment/staging_connector');
const worker = fs.readFileSync(path.join(folder, 'registry-worker.js'), 'utf8');
const content = fs.readFileSync(path.join(folder, 'registry-content.js'), 'utf8');
const helper = worker.slice(worker.indexOf('async function registryTnGridReply'), worker.indexOf('async function registryMessage'));
const progress = content.slice(content.indexOf('let tnPendingGrid='), content.indexOf('async function tnSearch('));
const tick = () => new Promise(resolve => setImmediate(resolve));
const cases = process.env.CC_GATE_REPAIR_ROSTER
  ? JSON.parse(fs.readFileSync(process.env.CC_GATE_REPAIR_ROSTER, 'utf8')).slice(0, 100)
  : [{name:'ISSA FOUNDATION'},{name:'SONGS OF LOVE'}];

async function scenario(name,{replyMs,loading=true,replace=false,blank=false,hard=60000,wrongName=false}) {
  let now=0, issued=0, inspected=0, sequence=0;
  const timers=new Map(), evidence={ok:true,evidence:{complete:true,rows:[],total:0}};
  const schedule=(fn,ms)=>{const key=++sequence;timers.set(key,{fn,at:now+ms});return key;};
  const job={tab:8,pending:'original',activeExpiresAt:hard};
  const page={document:{querySelector:selector=>({value:selector.includes('Name_')?(wrongName?'other':name):''}),
    querySelectorAll:()=>loading?[{}]:[]},visible:()=>true,name};
  vm.createContext(page);
  vm.runInContext(progress,page);
  if(!blank)vm.runInContext("tnPendingGrid={command:'original',name}",page);
  const ctx={Date:{now:()=>now},setTimeout:schedule,clearTimeout:key=>timers.delete(key),
    owned:new Set([8]),isActive:j=>j===job,diagnostic:()=>{},chrome:{tabs:{sendMessage:async(tab,m)=>{
      inspected++;assert.equal(tab,8);assert.equal(m.action,'registry-tn-grid-progress');
      return {loading:page.tnGridLoadingFor(m.gridCommand)};
    }}}};
  vm.createContext(ctx);vm.runInContext(helper,ctx);
  let settled=false,reply,finishedAt;
  const promise=ctx.registryTnGridReply(job,{gridCommand:'original',searchDeadline:45000,gridDeadline:hard},
    ()=>{issued++;return new Promise(resolve=>schedule(()=>resolve(evidence),replyMs));})
    .then(value=>{settled=true;reply=value;finishedAt=now;});
  if(replace)schedule(()=>{job.pending='different';},44000);
  while(!settled){
    await tick();
    if(settled)break;
    const [id,t]=[...timers].sort((a,b)=>a[1].at-b[1].at)[0];
    timers.delete(id);now=t.at;t.fn();
  }
  await promise;assert.equal(issued,1);
  return {ok:reply.ok,at:finishedAt,inspected};
}

test('only a submitted, still-loading, same-name Tennessee grid may finish late',async()=>{
  for(const {name} of cases){
    assert.deepEqual(await scenario(name,{replyMs:583}),{ok:true,at:583,inspected:0});
    assert.deepEqual(await scenario(name,{replyMs:51926}),{ok:true,at:51926,inspected:1});
    for(const state of [{loading:false},{blank:true},{replace:true},{wrongName:true}]){
      assert.deepEqual(await scenario(name,{replyMs:51926,...state}),{ok:false,at:45000,inspected:1});
    }
    assert.deepEqual(await scenario(name,{replyMs:80000}),{ok:false,at:60000,inspected:1});
    assert.deepEqual(await scenario(name,{replyMs:51926,hard:48000}),{ok:false,at:48000,inspected:1});
  }
});
