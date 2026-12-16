const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const code=fs.readFileSync('deployment/dc-boss-ui.js','utf8');
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
function setup(item,mode='healthy'){
 const callbacks=new Set(),calls=[],posted=[],traces=[];
 const origin='https://charityclarity-final-four-29-2.onrender.com',now=Date.now()/1000;
 const request={state:'DC',operation:'discover',discovery_schema:1,name:item.name,ein:item.ein,run_id:'a'.repeat(32),issued_at:now-1,expires_at:now+(mode==='capture-expired'?2:80),terms:[item.name],url:'https://boss.dc.gov/business/business-license-search'};
 const row={state:'DC',ein:item.ein,organization_name:item.name,dc_discovery_source:'dc-boss-discovery-v1',
  status:'Current',success:true,matched_registry_identifier:'400220000271',matched_registry_name:item.name,
  comments:'LOCAL MODELED completed master result',computed_due_date:'2028-12-31',app_version:'local-test'};
 const window={addEventListener:(type,fn)=>{assert.equal(type,'message');callbacks.add(fn);},removeEventListener:(_,fn)=>callbacks.delete(fn),
  postMessage(message,target){
   assert.equal(target,origin);posted.push(message);
   if(message.direction==='cancel')return;
   assert.equal(JSON.stringify(message).includes('LOCAL-CREDENTIAL'),false);
   queueMicrotask(()=>{
    const response={source:window,origin,data:{channel:message.channel,direction:'response',id:message.id,
     result:{ok:mode!=='source-refusal',request:message.request,...(mode==='source-refusal'?{reason:'source_verification_required'}:{})}}};
    for(const callback of [...callbacks])callback({...response,origin:'https://other.test/',data:{...response.data,result:{ok:true,injected:true}}});
    for(const callback of [...callbacks])callback(response);
   });
  }};
 async function fetch(url,options){
  assert.equal(url,origin+'/api/final-four-connector');assert.equal(options.headers.Authorization,'Bearer LOCAL-CREDENTIAL');
  const p=JSON.parse(options.body);calls.push(p.action);let value;
  if(mode==='api-invalid')return {ok:false,json:async()=>({error:'DC evidence invalid'})};
  if(p.action==='dc-boss-start')value={token:'signed-start',request};
  else if(p.action==='dc-boss-search'){
   assert.equal(p.outcome.injected,undefined);
   value=mode==='source-refusal'?{phase:'complete',result:{...row,status:'Site Not Reachable',success:false,matched_registry_identifier:'',matched_registry_name:'',source_availability:{schema:1,kind:'source_error'}}}
    :{phase:'inspect',token:'signed-inspect',request:{...request,operation:'inspect',targets:[{identifier:row.matched_registry_identifier,name:item.name}]}};
  }else if(p.action==='dc-boss-finish')value={phase:'capture',token:'signed-capture',result:row,requests:[{...request,operation:'detail',identifier:row.matched_registry_identifier}]};
  else if(p.action==='dc-boss-capture')value={phase:'complete',result:{...row,status:mode==='archive-changed-status'?'Delinquent':row.status,evidence_url:'/state-snapshots/'+'b'.repeat(64)+'.pdf'}};
  else throw Error('Unexpected action '+p.action);
  return {ok:true,json:async()=>structuredClone(value)};
 }
 const api=vm.runInNewContext(code+'\n({dcBossLookup,dcBossMessage})',
  {window,location:{origin},crypto,AbortController,AbortSignal,DOMException,fetch,setTimeout,clearTimeout,Date});
 const options={apiBase:origin,credentials:{admin_passcode:'LOCAL-CREDENTIAL'},name:item.name,ein:item.ein,aliases:[],trace:(...t)=>traces.push(t)};
 return {api,options,calls,posted,traces,row,callbacks};
}

test('500 distinct organization inputs complete server-directed discovery, inspection and original archive without credential transmission to collector',async()=>{
 assert.equal(new Set(roster.map(r=>r.ein)).size,500);
 for(const item of roster){
  const s=setup(item),result=await s.api.dcBossLookup(s.options);
  assert.equal(result.status,'Current');assert.equal(result.organization_name,item.name);assert.equal(result.ein,item.ein);
  assert.equal(result.matched_registry_identifier,'400220000271');assert.match(result.evidence_url,/^\/state-snapshots\/[b]{64}\.pdf$/);
  assert.deepEqual(s.calls,['dc-boss-start','dc-boss-search','dc-boss-finish','dc-boss-capture']);
  assert.equal(s.posted.filter(m=>m.direction==='request').length,3);assert.equal(s.callbacks.size,0);
 }
});

test('a source refusal stays unavailable and a rejected API proof stays uncertain',async()=>{
 for(const [mode,status]of [['source-refusal','Site Not Reachable'],['api-invalid','Unable to Confirm']]){
  const s=setup(roster[0],mode),result=await s.api.dcBossLookup(s.options);
  assert.equal(result.status,status);assert.equal(result.success,false);
  assert.equal(Boolean(result.matched_registry_identifier),false);assert.equal(s.calls.includes('dc-boss-finish'),false);
 }
});

test('capture failure or expired image allowance retains the verified master status without new queries',async()=>{
 for(const mode of ['capture-expired','archive-changed-status']){
  const s=setup(roster[0],mode),result=await s.api.dcBossLookup(s.options);
  assert.equal(result.status,'Current');assert.equal(result.comments,s.row.comments);assert.equal(result.evidence_url,undefined);
  assert.equal(s.calls.filter(a=>a==='dc-boss-search').length,1);
  if(mode==='capture-expired')assert.equal(s.calls.includes('dc-boss-capture'),false);
 }
});

test('an already stopped run makes no API request or collector command',async()=>{
 const s=setup(roster[0]),controller=new AbortController();controller.abort();
 await assert.rejects(s.api.dcBossLookup({...s.options,signal:controller.signal}),{name:'AbortError'});
 assert.equal(s.calls.length,0);assert.equal(s.posted.length,0);
});
