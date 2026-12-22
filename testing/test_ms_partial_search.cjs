const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const script=fs.readFileSync(path.join(__dirname,'../deployment/staging_connector/registry-worker.js'),'utf8');
const snippet=script.slice(script.indexOf('async function msRetryPartialSearch('),script.indexOf('async function performRegistryQuery('));
const denied={ok:false,reason:'NY_CONNECTOR_MS_SEARCH_DENIED',ms_diagnostic:{
  http_status:403,request_started:true,field_still_matches:true,reused_form:true}};
const roster=process.env.CC_OK_TEST_ROSTER ? JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')) :
  [{name:'Northeast Hospital Corporation',ein:'04-2121317'}];
function runCase(name,returns,change=()=>{}) {
  const calls=[],delays=[], job={tab:7,activeExpiresAt:60000,pending:'signed',generation:1};
  const query={state:'MS',operation:'search',name};
  const ctx=vm.createContext({P:{TRIAL_ORIGIN:true},Date:{now:()=>1000},owned:new Set([7]),isActive:()=>true,
    diagnostic(){},nap:async ms=>{delays.push(ms);change(job);},
    registryMessage:async(j,m)=>{assert.equal(j,job);assert.equal(m.query,query);assert.equal(m.requireConfirmedResponse,true);
      assert.equal(m.requireFreshGrid,true);calls.push(m.query.name);return returns;}});
  vm.runInContext(snippet,ctx);
  return {run:(input=denied)=>ctx.msRetryPartialSearch(job,query,input),calls,delays,job};
}
test('partial progress recovers only the pending term, with one delay and one submission',async()=>{
  for(const org of roster) for(const next of [{ok:true,evidence:{total:0}},{ok:true,evidence:{total:1}},denied]){
    const r=runCase(org.name,next);assert.equal(await r.run(),next);
    assert.equal(await r.run(),denied);assert.deepEqual(r.calls,[org.name]);assert.deepEqual(r.delays,[5000]);
  }
});
test('cooldown, authentication, missing form provenance, stale input, cancellation and deadlines are respected',async()=>{
  for(const partial of [{reason:'NY_CONNECTOR_MS_SEARCH_COOLDOWN'},{ms_diagnostic:{...denied.ms_diagnostic,http_status:401}},
    {ms_diagnostic:{...denied.ms_diagnostic,reused_form:undefined}},{ms_diagnostic:{...denied.ms_diagnostic,field_still_matches:false}},
    {ms_diagnostic:{...denied.ms_diagnostic,request_started:false}}]){
    const r=runCase('sample',{}),answer={...denied,...partial};assert.equal(await r.run(answer),answer);
    assert.deepEqual(r.calls,[]);assert.deepEqual(r.delays,[]);
  }
  for (const change of [j=>j.closed=true,j=>j.tab=8,j=>j.generation++,j=>j.pending='new',j=>j.activeExpiresAt=0]){
    const r=runCase('sample',{},change);assert.equal(await r.run(),denied);assert.deepEqual(r.calls,[]);
  }
  const r=runCase('sample',{});r.job.activeExpiresAt=10000;assert.equal(await r.run(),denied);assert.deepEqual(r.delays,[]);
});
