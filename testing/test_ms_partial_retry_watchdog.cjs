const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),cp=require('node:child_process');
const root=path.resolve(__dirname,'..');
const relative='deployment/staging_connector/registry-worker.js';
const candidate=fs.readFileSync(path.join(root,relative),'utf8');
const prior=cp.execFileSync('git',['show','e4ff8e29f392b69ec5bb5201ac01af5d8d325cdc:'+relative],{cwd:root,encoding:'utf8'});
const observed=require('./fixtures/ms-reported-20261222/observed-traces.json');
const record=observed.cases.find(c=>c.source_file.endsWith('2026-12-22.xlsx'));
const stalled=record.events.find(e=>e.reason==='NY_CONNECTOR_INCOMPLETE');
const deniedTrace=stalled.diagnostics.filter(d=>d.type==='ms-page').map(d=>JSON.parse(d.detail)).find(d=>d.http_status===403);
const watchdog=JSON.parse(stalled.diagnostics.find(d=>d.type==='ms-page'&&d.detail.includes('REGISTRY_GRID_WATCHDOG')).detail);
const denied={ok:false,reason:'NY_CONNECTOR_MS_SEARCH_DENIED',ms_diagnostic:deniedTrace};
const incomplete={ok:false,reason:'NY_CONNECTOR_INCOMPLETE',ms_diagnostic:watchdog};
// Later real successes establish the reported query was answerable. The
// continuation below is a controlled transport response, not a claim that
// this extra attempt happened during the original run or a new live check.
const name=stalled.query;
// Routing-only success stub: do not manufacture source rows or a completed
// no-record response for this real organization. The evidence gate is separate.
const completed={ok:true};
function harness(source,sequence,options={}) {
 let clock=1000,index=0;
 const calls=[],navigation=[],delays=[];
 const job={registryState:'MS',tab:7,msReusableForm:true,pending:'signed-query',generation:1,
  sender:{url:'https://charityclarity-final-four-29-2.onrender.com/'},activeExpiresAt:options.expiresAt||61000};
 const context=vm.createContext({URL,Date:{now:()=>clock},P:{TRIAL_ORIGIN:true,validQuery:()=>true,registryAllowed:()=>true},
  owned:new Set([7]),isActive:()=>!job.closed,diagnostic(){},
  wfAwait:(_j,_s,fn)=>fn(),wfReturn:(_j,_s,v)=>v,
  chrome:{tabs:{get:async()=>({url:'https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx'})}},
  nap:async ms=>{delays.push(ms);clock+=ms;options.afterDelay?.(job);}});
 vm.runInContext(source,context);
 context.registryReady=async()=>({ready:true});
 context.registryNavigate=async(j,url,budget)=>{navigation.push({url,budget,pending:j.pending});assert.equal(j.activeExpiresAt,job.activeExpiresAt);};
 context.registryMessage=async(j,m)=>{
  assert.equal(j,job);assert.equal(m.query.name,name);assert.equal(m.query.state,'MS');
  assert.equal(job.pending,'signed-query');assert(m.budgetMs<=job.activeExpiresAt-clock);
  calls.push(m);const response=sequence[index++];assert(response,'unexpected additional submission');
  if(response===incomplete)clock+=8000;
  return response;
 };
 return {job,calls,navigation,delays,run:()=>context.performRegistryQueryInner(job,{state:'MS',operation:'search',name})};
}
test('recorded Farmlink denial then delayed-retry watchdog reaches existing fresh-form recovery only on candidate',async()=>{
 const before=harness(prior,[denied,incomplete,completed]);
 assert.equal(await before.run(),incomplete);assert.equal(before.navigation.length,0);assert.equal(before.calls.length,2);
 const after=harness(candidate,[denied,incomplete,completed]);const expires=after.job.activeExpiresAt;
 assert.equal(await after.run(),completed);assert.equal(after.navigation.length,1);assert.equal(after.calls.length,3);
 assert.deepEqual(after.delays,[5000]);assert.equal(after.job.activeExpiresAt,expires);
 assert.equal(after.job.msReusableForm,true);assert.equal(after.navigation[0].pending,'signed-query');
 assert.equal(after.calls[1].requireConfirmedResponse,true);assert.equal(after.calls[2].requireFreshGrid,undefined);
});
test('success and repeat denial do not acquire an extra navigation or request',async()=>{
 for(const result of [completed,denied]){
  const h=harness(candidate,[denied,result]);assert.equal(await h.run(),result);
  assert.equal(h.calls.length,2);assert.equal(h.navigation.length,0);assert.deepEqual(h.delays,[5000]);
 }
});
test('source errors and explicit cooldown after the delayed retry retain existing exclusions',async()=>{
 for(const reason of ['NY_CONNECTOR_MS_SEARCH_UNAVAILABLE','NY_CONNECTOR_MS_SEARCH_REJECTED','NY_CONNECTOR_MS_SEARCH_DENIED',
  'NY_CONNECTOR_MS_SEARCH_INTERRUPTED','NY_CONNECTOR_MS_SEARCH_COOLDOWN']){
  const failed={ok:false,reason};const h=harness(candidate,[denied,failed]);
  assert.equal(await h.run(),failed);assert.equal(h.navigation.length,0);assert.equal(h.calls.length,2);
 }
});
test('insufficient original deadline leaves watchdog inconclusive without another submission',async()=>{
 const h=harness(candidate,[denied,incomplete],{expiresAt:40000});const expires=h.job.activeExpiresAt;
 assert.equal(await h.run(),incomplete);assert.equal(h.calls.length,2);assert.equal(h.navigation.length,0);
 assert.equal(h.job.activeExpiresAt,expires);assert.equal(h.job.msReusableForm,false);
});
test('cancellation or changed command during delay prevents submission',async()=>{
 for(const afterDelay of [j=>j.closed=true,j=>j.pending='replaced',j=>j.generation++,j=>j.tab=9]){
  const h=harness(candidate,[denied],{afterDelay});assert.equal(await h.run(),denied);
  assert.equal(h.calls.length,1);assert.equal(h.navigation.length,0);
 }
});
test('a fresh-form failure stops after one existing recovery and cannot become a negative',async()=>{
 const h=harness(candidate,[denied,incomplete,incomplete]);const result=await h.run();
 assert.equal(result.ok,false);assert.equal(result.evidence,undefined);assert.equal(h.calls.length,3);
 assert.equal(h.navigation.length,1);assert.equal(h.job.msReusableForm,false);
});
