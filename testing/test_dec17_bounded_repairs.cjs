const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const roster=JSON.parse(fs.readFileSync(process.env.CC_REPAIR_ROSTER,'utf8'));
assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
const worker=fs.readFileSync('deployment/staging_connector/worker.js','utf8');
const watchdog=worker.slice(worker.indexOf('function startNySourceWatchdog('),worker.indexOf('async function performSearch('));
function clockModel(state='NY',trial=true){let callback,cleared=false;const closed=[];const job={registryState:state,pending:'cmd',command:{id:'cmd'}};
 const ctx={P:{TRIAL_ORIGIN:trial},isActive:()=>true,close:(j,reason)=>closed.push(reason),setTimeout:(fn,ms)=>{assert.equal(ms,20000);callback=fn;return 1;},clearTimeout:id=>{assert.equal(id,1);cleared=true;}};
 vm.createContext(ctx);vm.runInContext(watchdog,ctx);return {job,ctx,closed,fire:()=>callback?.(),start:()=>ctx.startNySourceWatchdog(job,'cmd'),cleared:()=>cleared};}
test('500 NY inputs: 20-second source watchdog closes only the owned pending NY command; completed and changed commands stay untouched',()=>{
 for(const org of roster){
  const m=clockModel();m.job.ein=org.ein;const stop=m.start();m.fire();assert.deepEqual(m.closed,['NY_CONNECTOR_SOURCE_UNRESPONSIVE']);stop();assert(m.cleared());
  const done=clockModel();const clear=done.start();clear();done.fire();assert.deepEqual(done.closed,[]);
  for(const change of [j=>j.closed=true,j=>j.pending='different',j=>j.command.id='different']){const m=clockModel();m.start();change(m.job);m.fire();assert.deepEqual(m.closed,[]);}
  for(const state of ['MS','NC','NV','GA','DC','OK','IL']){const m=clockModel(state);m.start();m.fire();assert.deepEqual(m.closed,[]);}
  const legacy=clockModel('NY',false);legacy.start();legacy.fire();assert.deepEqual(legacy.closed,[]);
 }
 assert(worker.includes('stopNySourceWatchdog = startNySourceWatchdog(job, id)'));assert(worker.includes('stopNySourceWatchdog();'));
});
const uiSource=fs.readFileSync('web-staging/identity-review.js','utf8');
class El{constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.handlers={};this.textContent='';}appendChild(e){this.children.push(e);return e;}setAttribute(k,v){this.attributes[k]=v;}getAttribute(k){return this.attributes[k];}addEventListener(k,fn){this.handlers[k]=fn;}}
const all=e=>[e,...e.children.flatMap(all)];
const window={};vm.runInNewContext(uiSource,{window,URL,document:{createElement:t=>new El(t)}});
const api=window.CCIdentityReview,pdf='/state-snapshots/'+'a'.repeat(64)+'.pdf',otherPdf='/state-snapshots/'+'b'.repeat(64)+'.pdf';
test('500 OK + 500 NC inputs: confirmed original appears under comments, correct record only, implicit exclusion retains explicit Reject',async()=>{
 for(const org of roster)for(const state of ['OK','NC'])for(const status of ['Current','Unable to Confirm']){
  const first={id:'first',name:org.name,identifier:'111',evidence_url:pdf,decision:'accept'},other={id:'other',name:org.name+' Other',identifier:'222',evidence_url:otherPdf,decision:'reject',implicit_decision:true};
  const row={state,ein:org.ein,status,success:status==='Current',matched_registry_identifier:'111',matched_registry_name:org.name,reason_code:'USER_IDENTITY_REVIEW',identity_anchor:'user_reviewed',identity_review:{token:'fixture',exclusive:true,candidates:[first,other]}};
  const comments=new El('td');api.renderEvidence(comments,row);const links=all(comments).filter(e=>e.tag==='a');assert.equal(links.length,1);assert(links[0].href.includes(encodeURIComponent(pdf)));assert(!links[0].href.includes(encodeURIComponent(otherPdf)));
  const parent=new El('td'),decisions=[];api.render(parent,row,async(id,action)=>decisions.push({id,action}),async()=>{});
  const rejectedCard=all(parent).find(e=>e.tag==='div'&&e.children.some(c=>c.textContent===other.name));assert(rejectedCard);
  assert(all(rejectedCard).some(e=>e.textContent==='Excluded when another record was chosen'));
  const reject=all(rejectedCard).find(e=>e.tag==='button'&&e.textContent==='Reject match');assert.equal(reject.disabled,false);await reject.handlers.click();assert.deepEqual(decisions,[{id:'other',action:'reject'}]);
  if(status==='Current'){
   const wrong=new El('td');api.renderEvidence(wrong,{...row,matched_registry_identifier:'999',matched_registry_name:'Unrelated'});assert.equal(all(wrong).filter(e=>e.tag==='a').length,0);
  }
 }
});
test('500 NY + 500 DC inputs: bounded source timeout does not auto-replay, ordinary unresolved states still receive recovery',async()=>{
 const create=vm.runInNewContext(fs.readFileSync('deployment/post-run-recovery.js','utf8')+'\ncreatePostRunRecovery',{AbortController,performance,setTimeout,clearTimeout});
 for(const org of roster)for(const state of ['NY','DC'])for(const protectedFailure of [true,false]){
  const row={ein:org.ein,state,organization_name:org.name,status:protectedFailure?'Site Not Reachable':'Unable to Confirm',success:false,reason_code:protectedFailure?(state==='NY'?'NY_SOURCE_UNRESPONSIVE':'DC_BOSS_SOURCE_UNRESPONSIVE'):'CONTROL_INCOMPLETE'};let calls=0;
  const recovery=create({lookup:async()=>{calls++;return row;},contains:()=>true,commit:()=>assert.fail('No invented result'),display:()=>{},rowBusy:()=>{},historyOnly:()=>false,statusLabel:r=>r.status,observe:()=>{}});
  await recovery.start([row],{});assert.equal(calls,protectedFailure?0:1);
 }
});
test('500 OK inputs: candidate reader reuses captured selected detail and reads only missing rival; wrong receipt cannot issue a read',async()=>{
 const source=fs.readFileSync('deployment/ok-first-pass-ui.js','utf8');
 const a=source.indexOf('for(const filing of result.filings)'),b=source.indexOf('result=await finish({...outcome,inspect_candidates:true,candidate_details:details});',a),loop=source.slice(a,b);
 for(const org of roster){
  const first={identifier:'111',name:org.name},second={identifier:'222',name:org.name+' Other'},calls=[];
  const outcome={detail:first,receipts:[{rows:[{id:'111',name:first.name},{id:'222',name:second.name}]}]};
  const context={result:{filings:[{id:'111',name:first.name},{id:'222',name:second.name}]},outcome,completed:[],details:[],
   plan:{id:'run',source_keys:[]},documentRetryId:null,saved:null,ein:org.ein,detailSignal:new AbortController().signal,signal:null,timeout:{aborted:false},trace(){},
   crypto:require('node:crypto').webcrypto,remember:()=>assert.fail('No partial result expected'),
   oklahomaMessage:async(command,request)=>{assert.equal(command,'selected-detail');calls.push(request.filing);return {phase:'detail',detail:second};}};
  vm.createContext(context);const result=await vm.runInContext('(async()=>{'+loop+'return details;})()',context);
  assert.deepEqual(calls,['222']);assert.equal(result[0],first);assert.equal(result[1],second);
  context.result.filings=[{id:'999',name:'Unrelated'}];context.details=[];
  await assert.rejects(vm.runInContext('(async()=>{'+loop+'return details;})()',context),/differs from the completed searches/);
  assert.deepEqual(calls,['222']);
 }
});

test('500 DC inputs: real collector loop stops an unanswered POST after 20s, retains prior receipts, and cleans its owned resources',async()=>{
 let prefix=fs.readFileSync('testing/test_dc_boss_discovery.cjs','utf8');prefix=prefix.slice(0,prefix.indexOf("test('500 distinct actual organizations"));
 prefix=prefix.replace("function browserModel(item,mode='healthy'){","function browserModel(item,mode='healthy'){let epoch=Date.now();const clockDate={now:()=>epoch};");
 prefix=prefix.replace("emit('Network.loadingFinished',{requestId:id});value={next:'response'};","if(!(mode==='stalled'||mode==='stalled-second'&&queries>=2))emit('Network.loadingFinished',{requestId:id});value={next:'response'};");
 prefix=prefix.replace('URL,Date,Promise,JSON,Set','URL,Date:mode.startsWith(\'stalled\')?clockDate:Date,Promise,JSON,Set');
 prefix=prefix.replace('setTimeout:(fn,ms)=>setTimeout(fn,ms===100?0:ms)',"setTimeout:(fn,ms)=>{if(ms===100&&mode.startsWith('stalled')){if(queries>=(mode==='stalled'?1:2))epoch+=10000;queueMicrotask(fn);return 999;}return setTimeout(fn,ms===100?0:ms);}");
 const ctx={require,process:{env:{...process.env,CC_DC_BOSS_ROSTER500:process.env.CC_REPAIR_ROSTER}},module:{exports:{}},structuredClone,URL,Date,Promise,JSON,Set,Uint8Array,TextDecoder,atob,AbortController,setTimeout,clearTimeout,queueMicrotask};
 vm.runInNewContext(prefix+'\nmodule.exports={browserModel,request,sender};',ctx);
 const {browserModel,request,sender}=ctx.module.exports;
 for(const org of roster)for(const mode of ['stalled','stalled-second']){
  const d=request(org);if(mode==='stalled-second')d.terms.push(org.name+' Alternate');
  const model=browserModel(org,mode),result=await model.api.capture(d,sender,new AbortController().signal);
  assert.equal(result.ok,false);assert.equal(result.reason,'source_response_timeout');assert.equal(result.receipts.length,mode==='stalled'?0:1);
  assert.equal(model.state().closed,true);assert.equal(model.state().attached,false);assert.equal(model.state().handlers,0);
 }
});
