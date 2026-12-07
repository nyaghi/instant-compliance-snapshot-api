const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const script = fs.readFileSync(path.join(__dirname, '../browser-connector/ok-first-pass-worker.js'), 'utf8');
const roster = process.env.CC_OK_TEST_ROSTER ? JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')) : [{name:'Example Charity',ein:'12-3456789'}];

async function run(org, mode) {
  let clock = 0, submitted = 0, closed = 0, seenAt = 0, listener;
  let url, selected = false;
  const id = org.ein.replace(/\D/g,'');
  const submittedName = mode==='suffix' ? org.name+', Inc.' : org.name;
  const origin = 'https://charityclarity-final-four-29-2.onrender.com';
  const tabs = {
    create: async info => {url=info.url; assert.equal(info.active,false); return {id:9};},
    update: async (_,info) => {url=info.url; selected=true; seenAt=clock;},
    get: async () => ({id:9,url,status:'complete'}),
    remove: async () => {closed++;},
    sendMessage: async (_,message) => {
      if (selected) {
        if (mode==='detail' && clock-seenAt<14500) return {verification:true};
        return {result:{identifier:id,name:org.name}};
      }
      if (message.command==='submit') {assert.equal(message.term,org.name); submitted++; seenAt=clock; return {phase:'dispatched'};}
      assert.equal(message.command,'inspect');
      if (!submitted) return {phase:'name'};
      if (mode==='blocked' || (mode==='results' && clock-seenAt<6000)) return {phase:'verification',rejected:false};
      return {phase:'rows',rows:[{id,name:org.name}]};
    }
  };
  const chrome={tabs, runtime:{id:'test',onMessage:{addListener:fn=>{listener=fn;}}},
    storage:{session:{get:async()=>({}),remove:async()=>{}}}};
  vm.runInNewContext(script,{chrome,URL,Date:{now:()=>clock},
    setTimeout:fn=>{clock+=200;queueMicrotask(fn);},
    captureOklahomaDetail:async (_,record)=>({result:{...record,image:'fixture'}})});
  const result=await new Promise(resolve=>listener({action:'ok-first-pass',command:'start',id:'a'.repeat(36),name:submittedName,terms:[org.name]},
    {id:'test',frameId:0,url:origin,tab:{id:42,windowId:2}},resolve));
  assert.equal(submitted,1);
  assert.equal(closed,1);
  assert.ok(clock<=25000);
  if(mode==='suffix' && (org.name.toLowerCase().match(/[a-z0-9]+/g)||[]).length<2){
    assert.equal(result.phase,'complete');
    assert.equal(result.receipts[0].phase,'rows');
    assert.equal(result.receipts[0].rows.length,1);
  }else if(mode==='blocked'){
    assert.equal(result.phase,'source-unavailable');
    assert.equal(result.at,'search results');
    assert.equal(clock,25000);
    assert.equal(result.requestId,undefined);
  }else{
    assert.equal(result.phase,'detail');
    assert.equal(result.detail.identifier,id);
    assert.equal(result.detail.name,org.name);
    assert.equal(result.receipts.length,1);
  }
}
test('Oklahoma waits on the same page for delayed results and detail, then closes any unresolved check',async()=>{
  assert.equal(new Set(roster.map(x=>x.ein)).size,roster.length);
  for(const org of roster){
    for(const mode of ['ordinary','results','detail','blocked']) await run(org,mode);
  }
  console.log(roster.length+' distinct organizations, four timing conditions each');
});

test('a filing-name suffix difference still binds the detail to the actual returned name',async()=>{
  for(const org of roster){
    const name=org.name.replace(/[,\s]+(?:inc\.?|incorporated)$/i,'').trim();
    await run({...org,name},'suffix');
  }
  await run({name:'YWCA USA',ein:'13-1624103'},'suffix');
});

test('already-loaded connectors finish from the same search, or release it without a verification prompt',async()=>{
  const ui=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  for(const org of roster){
    for(const finishes of [true,false]){
      const commands=[];
      let finishesPosted=0;
      const env=vm.createContext({AbortSignal,performance:{now:()=>commands.length?10000:0},
        fetch:async (_url,opts)=>{
          const data=JSON.parse(opts.body);
          let value={id:'request',terms:[org.name],token:'signed'};
          if(data.action==='ok-first-finish'){
            finishesPosted++;
            value={state:'OK',ein:org.ein,status:'Current',success:true,evidence_url:'fixture.pdf'};
          }
          return {ok:true,json:async()=>value};
        }});
      vm.runInContext(ui,env);
      env.oklahomaMessage=async(command,request)=>{
        assert.equal(request.id,'request');commands.push(command);
        return command==='resume' && finishes?{phase:'detail'}:{phase:'verification'};
      };
      const result=await env.oklahomaLookup({apiBase:'',credentials:{},name:org.name,ein:org.ein,aliases:[]});
      assert.deepEqual(commands,finishes?['start','resume']:['start','resume','cancel']);
      assert.equal(finishesPosted,Number(finishes));
      assert.equal(result.status,finishes?'Current':'Site Not Reachable');
      assert.equal(result.ok_first_pass,undefined);
      const display=vm.createContext({window:{}});
      vm.runInContext(fs.readFileSync(path.join(__dirname,'../web-staging/identity-review.js'),'utf8'),display);
      assert.equal(display.window.CCIdentityReview.statusLabel(result),result.status);
      assert.equal(display.window.CCIdentityReview.reviewHandoff(result),'');
    }
  }
});
