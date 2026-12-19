const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const code=fs.readFileSync('deployment/dc-boss-ui.js','utf8'),collector=require('../deployment/staging_connector/dc-boss-discovery.js');
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
function setup(item,mode='healthy'){
 const origin='https://charityclarity-final-four-29-2.onrender.com',callbacks=new Set(),posted=[],calls=[],traces=[];
 const now=Date.now()/1000,request={state:'DC',operation:'discover',discovery_schema:1,ein:item.ein,name:item.name,
  run_id:'a'.repeat(32),url:'https://boss.dc.gov/business/business-license-search',issued_at:now-1,expires_at:now+80,terms:[item.name]};
 const targets=Array.from({length:31},(_,i)=>({identifier:String(400220000271+i),name:item.name,license_id:i.toString(16).padStart(8,'0')+'-0000-4000-8000-000000000001'}));
 const requests=[targets.slice(0,20),targets.slice(20)].map(targets=>{const r={...request,operation:'inspect',targets};delete r.terms;return r;});
 const result={state:'DC',ein:item.ein,organization_name:item.name,dc_discovery_source:'dc-boss-discovery-v1',success:true,status:'Not Registered'};
 const window={addEventListener:(_,fn)=>callbacks.add(fn),removeEventListener:(_,fn)=>callbacks.delete(fn),
  postMessage(m){posted.push(m);if(m.direction!=='request')return;
   assert.equal(JSON.stringify(m).includes('LOCAL-CREDENTIAL'),false);
   if(m.request.operation==='inspect'){assert.equal(collector.valid(m.request),true);assert.ok(m.request.targets.length<=20);}
   const failed=mode==='refused'&&m.request.operation==='inspect'&&m.request.targets.length===11;
   queueMicrotask(()=>{for(const fn of [...callbacks])fn({source:window,origin,data:{channel:m.channel,direction:'response',id:m.id,
    result:failed?{ok:false,request:m.request,reason:'source_verification_required'}:{ok:true,request:m.request,details:m.request.targets||[]}}});});
  }};
 const fetch=async(url,opts)=>{const p=JSON.parse(opts.body);calls.push(p);let value;
  if(p.action==='dc-boss-start')value={token:'signed-start',request};
  else if(p.action==='dc-boss-search')value={phase:'inspect',token:'signed-all-targets',requests};
  else if(p.action==='dc-boss-finish'){
   assert.equal(p.token,'signed-all-targets');assert.equal(p.outcome.inspection_batches.length,2);
   assert.deepEqual(p.outcome.inspection_batches.map(x=>x.request),requests);
   assert.deepEqual(p.outcome.inspection_batches.map(x=>x.request.expires_at),[request.expires_at,request.expires_at]);
   const failed=p.outcome.inspection_batches.some(x=>!x.ok);
   value={phase:'complete',result:failed?{...result,success:false,status:'Unable to Confirm'}:result};
  }else throw Error('Unexpected action '+p.action);
  return{ok:true,json:async()=>structuredClone(value)};
 };
 const api=vm.runInNewContext(code+'\n({dcBossLookup})',{window,location:{origin},crypto,fetch,AbortController,AbortSignal,DOMException,Date,setTimeout,clearTimeout});
 return{api,requests,posted,calls,callbacks,traces,options:{apiBase:origin,credentials:{admin_passcode:'LOCAL-CREDENTIAL'},name:item.name,ein:item.ein,aliases:[],trace:(...v)=>traces.push(v)}};
}
test('500 distinct organizations send signed 20+11 inspections to installed connector142 before finishing',async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const item of roster){
  const s=setup(item),out=await s.api.dcBossLookup(s.options);
  assert.equal(out.status,'Not Registered');assert.equal(out.success,true);
  assert.deepEqual(s.calls.map(x=>x.action),['dc-boss-start','dc-boss-search','dc-boss-finish']);
  assert.deepEqual(s.posted.filter(x=>x.direction==='request').map(x=>x.request.operation),['discover','inspect','inspect']);
  assert.equal(s.callbacks.size,0);
 }
});
test('later source refusal and cancellation cannot produce a negative result or new allowance',async()=>{
 const s=setup(roster[0],'refused'),out=await s.api.dcBossLookup(s.options);
 assert.equal(out.status,'Unable to Confirm');assert.equal(out.success,false);
 assert.equal(s.traces.filter(x=>x[0]==='DC BOSS inspection observed').length,2);
 assert.equal(s.callbacks.size,0);
 const stopped=setup(roster[0]),controller=new AbortController();controller.abort();
 await assert.rejects(stopped.api.dcBossLookup({...stopped.options,signal:controller.signal}),{name:'AbortError'});
 assert.equal(stopped.calls.length,0);assert.equal(stopped.posted.length,0);
});
