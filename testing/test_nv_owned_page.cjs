const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const dir = path.join(__dirname, '../deployment/staging_connector');
const worker = fs.readFileSync(path.join(dir, 'registry-worker.js'), 'utf8');
const source = worker.slice(worker.indexOf('async function takeNevadaPage('), worker.indexOf('async function registryNavigate('));
const search = 'https://orion.nv.gov/portal/public/#/search';
function session({tab = {}, held = {}, reply = {}, origin = 'staging'} = {}) {
  const saved = {id:2, sourceTab:1, sourceDocument:'sender', document:'source', expiresAt:81000, ...held};
  const calls = [], removed = [];
  const owned = new Set([2]);
  const env = vm.createContext({URL, Date:{now:()=>1000}, nvIdle:saved, owned,
    chrome:{tabs:{get:async id=>id===1 ? {url:origin,windowId:4} : {url:search,windowId:4,...tab}}},
    registryOrigin:()=>new URL(search).origin, registryStart:()=>search, auroraBackgroundTrial:s=>s.url==='staging',
    registryReadinessMessage:async(job, cmd, end)=>{
      calls.push({cmd,end}); return {ok:true,documentId:'source',url:search,...reply};
    },
    diagnostic:()=>{}, registryNevadaBackgroundBegin:async()=>{}, removeOwned:async id=>{removed.push(id);owned.delete(id);}
  });
  vm.runInContext(source, env);
  const job = ()=>({sender:{tab:{id:1},documentId:'sender'},tab:null,activeExpiresAt:4000});
  return {env,owned,calls,removed,job};
}
test('same originating document can claim an owned page once; preparation shares original deadline', async()=>{
  const t=session(), a=t.job(), b=t.job();
  await Promise.all([t.env.takeNevadaPage(a), t.env.takeNevadaPage(b)]);
  assert.equal(a.finalFourReusableForm,true); assert.equal(a.nvDocument,'source');
  assert.equal(b.tab,null); assert.equal(t.calls.length,1);
  assert.equal(t.calls[0].end,4000); assert.equal(t.calls[0].cmd.action,'registry-nv-next-search');
});
test('different originating tab or document cannot consume a parked page', async()=>{
  for (const held of [{sourceTab:20},{sourceDocument:'new'}]) {
    const t=session({held}), job=t.job(); await t.env.takeNevadaPage(job);
    assert.equal(job.tab,null);assert.ok(t.env.nvIdle);assert.equal(t.calls.length,0);
  }
});
test('user-owned or navigating tabs are relinquished without closing or searching them', async()=>{
  for(const tab of [{active:true},{pendingUrl:'https://example.org/'},{url:'https://example.org/'}]){
    const t=session({tab}),job=t.job();await t.env.takeNevadaPage(job);
    assert.equal(job.tab,null);assert.equal(t.owned.size,0);assert.equal(t.calls.length,0);assert.equal(t.removed.length,0);
  }
});
test('expired, discarded, wrong window, replaced document and failed form fall back to an ordinary fresh navigation', async()=>{
  for(const options of [{held:{expiresAt:900}},{tab:{discarded:true}},{tab:{windowId:7}},
      {reply:{documentId:'different'}},{reply:{ok:false}},{origin:'elsewhere'}]){
    const t=session(options),job=t.job();
    const remove=t.env.removeOwned;
    t.env.removeOwned=async id=>{
      if (job.tab===id) job.closed=true; // Chrome may dispatch onRemoved before remove resolves.
      await remove(id);
    };
    await t.env.takeNevadaPage(job);
    assert.ok(!job.closed);
    assert.equal(job.tab,null);assert.equal(job.finalFourReusableForm,undefined);assert.deepEqual(t.removed,[2]);
  }
});
