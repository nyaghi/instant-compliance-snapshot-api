const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto');
const code=fs.readFileSync(process.env.CC_DC_BOSS_ASSET,'utf8');
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
const states='AK AL AR CA CO CT DC FL GA HI IL KS KY LA MA MD ME MI MN MS NC ND NH NJ NM NV NY OH OK OR PA RI SC TN VA WA WI WV'.split(' ');
function setup(item,enabled=true){
 const calls=[],callbacks=new Set(),origin='https://charityclarity-final-four-29-2.onrender.com';let submission;
 const window={CCNYConnector:{firststopReady:()=>true},
  addEventListener:(_,fn)=>callbacks.add(fn),removeEventListener:(_,fn)=>callbacks.delete(fn),
  postMessage(m){if(m.direction==='request')queueMicrotask(()=>{for(const f of [...callbacks])f({source:window,origin,data:{channel:m.channel,id:m.id,direction:'response',result:{ok:true,request:m.request}}});});}};
 const result=(state,kind)=>({state,ein:item.ein,organization_name:item.name,status:kind==='legacy'?'Site Not Reachable':'Not Registered',success:kind!=='legacy',
  ...(state==='DC'&&kind==='boss'?{dc_discovery_source:'dc-boss-discovery-v1',search_history_url:'/state-evidence/'+'a'.repeat(64)+'/search-history.pdf'}:{})});
 const fetch=async(url,o)=>{
  const p=JSON.parse(o.body);calls.push({url,p});let data;
  if(p.action==='dc-boss-start')data={token:'signed',request:{state:'DC',name:item.name,ein:item.ein,terms:[item.name],expires_at:Date.now()/1000+80}};
  else if(p.action==='dc-boss-search')data={phase:'complete',result:result('DC','boss')};
  else if(p.action==='start'){submission=p;data={token:'workflow',progressive_external_release:true};}
  else if(p.action==='poll'){
   const external=new Set(['NY','IL','GA','AL','NC','NV','TN','NM','MS','ND',...(p.dc_boss_firstpass||submission?.dc_boss_firstpass?['DC']:[])]);
   data={finished:1,results:submission.states.filter(s=>!external.has(s)).map(s=>result(s,s==='DC'?'legacy':'internal'))};
  }else data={ok:true};
  return {ok:true,json:async()=>data};
 };
 vm.runInNewContext(code,{window,document:{documentElement:{dataset:enabled?{ccDcBossSearch:'1'}:{}}},
  location:{origin,search:'',pathname:'/'},localStorage:{getItem:()=>null,setItem(){}},fetch,crypto,AbortController,AbortSignal,DOMException,
  performance,Date,URLSearchParams,setTimeout:(fn,ms)=>setTimeout(fn,ms===500?0:ms),clearTimeout});
 return {cc:window.CCOptimized,calls,callbacks,result,options:{apiBase:origin,name:item.name,ein:item.ein,credentials:{admin_passcode:'LOCAL'},
  externalLookup:async state=>{assert.notEqual(state,'DC');return result(state,'existing');}}};
}
test('generated deployed transport routes 500 distinct DC checks directly to BOSS only with the loaded collector capability',async()=>{
 for(const item of roster){
  const s=setup(item),rows=await s.cc.run({...s.options,states:['DC']});
  assert.equal(rows.length,1);assert.equal(rows[0].dc_discovery_source,'dc-boss-discovery-v1');
  assert.deepEqual(s.calls.map(c=>c.p.action),['dc-boss-start','dc-boss-search']);assert.equal(s.callbacks.size,0);
 }
});
test('legacy collectors retain the existing server route; no false BOSS capability is assumed',async()=>{
 const s=setup(roster[0],false),rows=await s.cc.run({...s.options,states:['DC']});
 assert.equal(rows[0].status,'Site Not Reachable');assert.equal(s.calls[0].p.action,'start');
 assert.equal(s.calls[0].p.dc_boss_firstpass,undefined);assert.equal(s.calls.some(c=>c.p.action==='dc-boss-start'),false);
});
test('all 38 states still return once and only DC moves to the BOSS lane',async()=>{
 const s=setup(roster[0]),rows=await s.cc.run({...s.options,states});
 assert.equal(rows.length,38);assert.equal(new Set(rows.map(r=>r.state)).size,38);
 assert.equal(rows.find(r=>r.state==='DC').dc_discovery_source,'dc-boss-discovery-v1');
 const submitted=s.calls.find(c=>c.p.action==='start').p;
 assert.equal(submitted.dc_boss_firstpass,true);assert.deepEqual(submitted.states,states);
 assert.equal(submitted.ok_firstpass,undefined);assert.equal(submitted.nd_firststop,true);
});
