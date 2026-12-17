const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),cp=require('node:child_process');
const root=path.join(__dirname,'..');
const candidate=fs.readFileSync(path.join(root,'deployment/staging_connector/registry-worker.js'),'utf8');
const baseline=cp.execFileSync('git',['show','HEAD:deployment/staging_connector/registry-worker.js'],{cwd:root,encoding:'utf8'});
const snippet=s=>s.slice(s.indexOf('async function msRetryPartialSearch('),s.indexOf('async function performRegistryQuery('));
const roster=JSON.parse(fs.readFileSync(process.env.CC_MS_TEST_ROSTER,'utf8'));
assert(roster.length>=300);assert.equal(new Set(roster.map(o=>o.ein.replace(/\D/g,''))).size,roster.length);
const denied={ok:false,reason:'NY_CONNECTOR_MS_SEARCH_DENIED',ms_diagnostic:{http_status:403,request_started:true,field_still_matches:true,reused_form:true}};
function harness(source,org,options={}) {
 let clock=1000;const calls=[],delays=[],events=[];
 const job={tab:7,activeExpiresAt:60000,pending:'q1',generation:1};
 const query={state:'MS',operation:'search',name:org.name};
 const good={ok:true,evidence:{term:query.name,total:0,complete:true}};
 const ctx=vm.createContext({P:{TRIAL_ORIGIN:options.trial!==false},Date:{now:()=>clock},owned:new Set([7]),isActive:()=>options.active!==false,
  diagnostic:(type,j,detail)=>events.push({type,detail}),nap:async ms=>{clock+=ms;delays.push(ms);options.change?.(job,ctx);},
  registryMessage:async(j,message)=>{assert.equal(j,job);assert.equal(message.query,query);assert.equal(message.requireConfirmedResponse,true);assert.equal(message.requireFreshGrid,true);assert(message.budgetMs>0&&message.budgetMs<=30000&&clock+message.budgetMs<=job.activeExpiresAt);calls.push({name:query.name,pending:job.pending});return options.response||good;}});
 vm.runInContext(snippet(source),ctx);
 return {job,query,good,calls,delays,events,ctx,run:(input=denied)=>ctx.msRetryPartialSearch(job,query,input)};
}
test('500 recorded organizations: later blocked name retains its own one-shot retry; old lookup-wide flag reproduces failure',async()=>{
 const proof=[];
 for(const org of roster){
  const old=harness(baseline,org),next=harness(candidate,org);
  for(const h of [old,next]){
   const deadline=h.job.activeExpiresAt;
   h.query.name=org.name+' Inc';h.job.pending='q2';
   assert.equal(await h.run(),h.good);
   h.query.name=org.name;h.job.pending='q3';
   const response=await h.run();
   assert.equal(response,h===old?denied:h.good);
   assert.equal(h.job.activeExpiresAt,deadline);
   assert.equal(await h.run(),denied);
  }
  assert.equal(old.calls.length,1);assert.equal(next.calls.length,2);
  assert.deepEqual(next.delays,[5000,5000]);
  assert.deepEqual(next.calls.map(x=>x.pending),['q2','q3']);
  proof.push({ein:org.ein,name:org.name,old_later_term_unretried:true,candidate_later_term_retried_once:true,deadline_unchanged:true,completed_terms_replayed:false});
 }
 if(process.env.CC_MS_MULTI_REPORT)fs.writeFileSync(process.env.CC_MS_MULTI_REPORT,JSON.stringify({passed:true,distinct_organizations:roster.length,source:'recorded organization inputs with synthetic paired HTTP403/confirmed-response conditions; no live source queries',cases:proof},null,2));
});
test('same term cannot gain another retry by changing command ID; failed retry remains bounded',async()=>{
 for(const org of roster){
  const h=harness(candidate,org,{response:denied});assert.equal(await h.run(),denied);
  h.job.pending='reissued-same-name';assert.equal(await h.run(),denied);
  assert.equal(h.calls.length,1);assert.deepEqual(h.delays,[5000]);
 }
});
test('300+ recorded inputs: cooldown, first-form, auth, wrong state/operation, invalid names and freshness retain rejection',async()=>{
 for(const org of roster){
  for(const patch of [{reason:'NY_CONNECTOR_MS_SEARCH_COOLDOWN'},{reason:'NY_CONNECTOR_MS_SEARCH_INTERRUPTED'},
   {ms_diagnostic:{...denied.ms_diagnostic,http_status:429}}, {ms_diagnostic:{...denied.ms_diagnostic,http_status:401}},
   {ms_diagnostic:{...denied.ms_diagnostic,reused_form:false}}, {ms_diagnostic:{...denied.ms_diagnostic,field_still_matches:false}},
   {ms_diagnostic:{...denied.ms_diagnostic,request_started:false}}]){
   const h=harness(candidate,org),input={...denied,...patch};assert.equal(await h.run(input),input);assert.equal(h.calls.length,0);assert.equal(h.delays.length,0);
  }
  for(const patch of [{state:'AL'},{operation:'detail'},{name:''},{name:'   '},{name:null}]){
   const h=harness(candidate,org);Object.assign(h.query,patch);assert.equal(await h.run(),denied);assert.equal(h.calls.length,0);assert.equal(h.delays.length,0);
  }
  const legacy=harness(candidate,org,{trial:false});assert.equal(await legacy.run(),denied);assert.equal(legacy.calls.length,0);
 }
});
test('300+ recorded inputs: cancellation, ownership, command and deadline changes prevent a late submission',async()=>{
 for(const org of roster){
  for(const change of [j=>j.closed=true,j=>j.tab=8,j=>j.generation++,j=>j.pending='other',j=>j.activeExpiresAt=0,(j,c)=>c.owned.delete(7)]){
   const h=harness(candidate,org,{change});assert.equal(await h.run(),denied);assert.equal(h.calls.length,0);
  }
  const h=harness(candidate,org);h.job.activeExpiresAt=12999;assert.equal(await h.run(),denied);assert.equal(h.delays.length,0);
  h.job.activeExpiresAt=13000;assert.equal(await h.run(),h.good);assert.equal(h.job.activeExpiresAt,13000);assert.equal(h.calls.length,1);
  h.query.name=org.name+' Inc';h.job.pending='later';assert.equal(await h.run(),denied);assert.equal(h.calls.length,1);
 }
});

test('500 recorded inputs exercise actual MS worker branch through two later denied names without replaying the completed first term',async()=>{
 const origin='https://charityclarity-final-four-29-2.onrender.com/';
 const form='https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx';
 for(const org of roster)for(const source of [baseline,candidate]){
  let clock=1000;const submitted=[],attempts=new Map(),delays=[];
  const job={registryState:'MS',tab:null,sender:{url:origin},activeExpiresAt:60000,pending:'q1',generation:1};
  const ctx=vm.createContext({URL,P:{TRIAL_ORIGIN:origin,validQuery:q=>q.state==='MS'&&q.operation==='search',registryAllowed:()=>true},
   Date:{now:()=>clock},owned:new Set([7]),isActive:()=>true,diagnostic(){},
   wfAwait:async(j,label,fn)=>fn(),wfReturn:(j,label,v)=>v,registryStart:()=>form,
   chrome:{tabs:{get:async()=>({url:form})}},
   registryReady:async()=>({}),registryNavigate:async j=>{j.tab=7;return {};},
   nap:async ms=>{clock+=ms;delays.push(ms);},
   registryMessage:async(j,m)=>{submitted.push(m.query.name);const n=(attempts.get(m.query.name)||0)+1;attempts.set(m.query.name,n);
    if(m.query.name!==org.name+' Foundation'&&n===1)return denied;
    return {ok:true,evidence:{term:m.query.name,total:0,complete:true}};}});
  const branch=source.slice(source.indexOf('async function performRegistryQueryInner('),source.indexOf('async function registryNcSelectedHistory('));
  vm.runInContext(snippet(source)+'\n'+branch,ctx);
  for(const [i,name] of [org.name+' Foundation',org.name+' Inc',org.name].entries()){
   job.pending='q'+(i+1);const result=await ctx.performRegistryQueryInner(job,{state:'MS',operation:'search',name});
   assert.equal(result.ok,source===baseline&&i===2?false:true);
  }
  assert.equal(job.activeExpiresAt,60000);
  assert.equal(attempts.get(org.name+' Foundation'),1);
  assert.equal(attempts.get(org.name+' Inc'),2);
  assert.equal(attempts.get(org.name),source===baseline?1:2);
  assert.deepEqual(delays,source===baseline?[5000]:[5000,5000]);
 }
});
