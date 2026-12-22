const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(process.env.CC_MS_WORKER_PATH||path.join(__dirname,'../deployment/staging_connector/registry-worker.js'),'utf8');
const observed=require('./fixtures/ms-reported-20261222/observed-traces.json');
const originals=observed.cases.flatMap(c=>c.events.map(e=>({source:c.source_file,query:e.query,diagnostics:e.diagnostics})))
 .filter(e=>e.query&&e.diagnostics?.some(d=>d.type==='ms-page'&&JSON.parse(d.detail).http_status===403&&JSON.parse(d.detail).reused_form===false));
const cnas=require('./fixtures/ms-initial-denial-20261222/cnas-original.json');
const distinct=[...new Map([...originals,{source:cnas.source_sha256,query:cnas.query,diagnostics:cnas.events}].map(x=>[x.query,x])).values()];
assert(distinct.length>=3);
function harness(record,next,options={}){
 let clock=1000;const calls=[],delays=[],diagnostics=[];
 const denied={ok:false,reason:'NY_CONNECTOR_MS_SEARCH_DENIED',ms_diagnostic:JSON.parse(record.diagnostics.find(d=>d.type==='ms-page'&&JSON.parse(d.detail).http_status===403).detail)};
 const job={registryState:'MS',tab:null,pending:'signed',generation:1,msReusableForm:false,activeExpiresAt:61000,sender:{url:'https://charityclarity-final-four-29-2.onrender.com/'}};
 const context=vm.createContext({URL,Date:{now:()=>clock},P:{TRIAL_ORIGIN:true,validQuery:()=>true,registryAllowed:()=>true},owned:new Set([7]),isActive:()=>!job.closed,diagnostic:(type,j,detail)=>diagnostics.push({type,detail}),wfAwait:(_j,_s,f)=>f(),wfReturn:(_j,_s,v)=>v,chrome:{tabs:{get:async()=>({url:'https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx'})}},nap:async ms=>{delays.push(ms);clock+=ms;options.afterDelay?.(job);}});
 vm.runInContext(source,context);
 context.registryNavigate=async j=>{j.tab=7;};context.registryReady=async()=>{};
 context.registryMessage=async(j,m)=>{calls.push(m);assert.equal(m.query.name,record.query);assert.equal(j.pending,'signed');return calls.length===1?denied:next;};
 return {job,calls,delays,diagnostics,denied,run:()=>context.performRegistryQueryInner(job,{state:'MS',operation:'search',name:record.query})};
}
test('five independently recorded initial-query403s can reach one same-form retry under original deadline',async()=>{
 for(const record of distinct){
  const completed={ok:true}; // Routing control only, not fabricated records or a real outcome.
  const h=harness(record,completed);const deadline=h.job.activeExpiresAt;
  assert.equal(await h.run(),completed,record.query);assert.equal(h.calls.length,2);
  assert.deepEqual(h.delays,[5000]);assert.equal(h.calls[1].requireConfirmedResponse,true);
  assert.equal(h.calls[1].requireFreshGrid,true);assert.equal(h.job.activeExpiresAt,deadline);
 }
});
test('an initial repeated refusal remains inconclusive and does not create another request',async()=>{
 const repeat={ok:false,reason:'NY_CONNECTOR_MS_SEARCH_DENIED'};const h=harness(distinct[0],repeat);
 assert.equal(await h.run(),repeat);assert.equal(h.calls.length,2);assert.deepEqual(h.delays,[5000]);
});
test('canceled or replaced initial commands cannot submit the delayed retry',async()=>{
 for(const afterDelay of [j=>j.closed=true,j=>j.tab=8,j=>j.generation++,j=>j.pending='replaced',j=>j.activeExpiresAt=0]){
  const h=harness(distinct[0],{ok:true},{afterDelay});assert.equal(await h.run(),h.denied);assert.equal(h.calls.length,1);
 }
});
