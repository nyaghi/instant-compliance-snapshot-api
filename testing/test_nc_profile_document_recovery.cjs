const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const roster=JSON.parse(fs.readFileSync(process.env.CC_NC_ROSTER500,'utf8'));
assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
const source=fs.readFileSync(process.env.CC_NC_RECOVERY_SOURCE||'deployment/staging_connector/registry-worker.js','utf8');
const extract=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const code=extract('async function registryReady(','async function registryNorthCarolinaVisibility(')+'\n'
 +extract('async function registryNavigate(','async function registryIllinoisOwnedVisibility(')+'\n'
 +extract('async function registryNorthCarolinaQuery(','async function registryGaSearch(');
const base='https://www.sosnc.gov/online_services/search/charities_profile/',url=base+'90000003',warning='NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR';
async function fixture(item,mode='recover',trial=true){
 let now=0,polls=[],reads=0,reloads=0,updates=0,captures=0;
 let current={documentId:'prior',url:base+'90000002',ready:true};
 const job={tab:1,registryState:'NC',activeExpiresAt:30000,ncProfiles:{'NCAPP-90000003':url},command:{id:'detail'},generation:1};
 const freshWarning={documentId:'warning',url,ready:false,source_failure:'REGISTRY_NC_PROFILE_SOURCE_ERROR'};
 const sequence=kind=>kind==='first'?[{...current},{...freshWarning}]:mode==='persistent'?[{...freshWarning},{...freshWarning,documentId:'new-warning'}]:mode==='stale-only'?[{...freshWarning}]:[{...freshWarning},{...freshWarning},{documentId:'fresh',url,ready:true}];
 const ctx={Date:{now:()=>now},URL,P:{TRIAL_ORIGIN:trial},owned:new Set([1]),diagnostic(){},
  registryOrigin:()=>new URL(url).origin,registryStart:()=>new URL(url).origin+'/online_services/search/by_title/search_charities',
  registryNevadaVisibleSnapshot:async()=>null,registryNorthCarolinaVisibility:async()=>null,
  wfAwait:(_,__,fn)=>fn(),wfReturn:(_,__,r)=>r,nap:async ms=>{now+=ms;},
  chrome:{tabs:{get:async()=>({url:current.url,active:true}),update:async(_,props)=>{updates++;polls=sequence('first');current={...current,url:props.url};},reload:async()=>{reloads++;polls=sequence('retry');}}},
  registryReadinessMessage:async()=>{reads++;if(polls.length)current=polls.shift();return {...current};},
  registryMessage:async(_,m)=>m.action==='registry-ready'?{...current}:{ok:true,evidence:{query:m.query,complete:true,fields:{Name:item.name,'Registration #':'',Status:'In-Process',profile_url:url}}},
  captureStateSnapshot:async()=>{captures++;return {query:{identifier:'NCAPP-90000003'},image:'fixture'};}};
 vm.createContext(ctx);vm.runInContext(code,ctx);
 let result,error;try{result=await ctx.registryNorthCarolinaQuery(job,{state:'NC',operation:'detail',identifier:'NCAPP-90000003',url,history:'profile'});}catch(e){error=e.message;}
 return {result,error,now,reads,reloads,updates,captures,job};
}
test('500 distinct NC inputs: existing single six-second profile retry waits for the new document instead of failing on the old warning',async()=>{
 for(const org of roster){const f=await fixture(org);assert.equal(f.error,undefined,JSON.stringify(f));assert.equal(f.result.ok,true);assert.equal(f.result.evidence.fields.Name,org.name);
  assert.equal(f.updates,1);assert.equal(f.reloads,1);assert.equal(f.captures,1);assert.equal(f.job.ncProfileErrorRetried,true);assert(f.now<6000);assert.equal(f.reads,5);
 }
});
test('a fresh warning still fails; a warning document that never changes uses the existing six-second limit without another retry or capture',async()=>{
 const p=await fixture(roster[0],'persistent');assert.equal(p.error,warning);assert.equal(p.reloads,1);assert.equal(p.captures,0);assert(p.now<6000);
 const s=await fixture(roster[0],'stale-only');assert.equal(s.error,'NY_CONNECTOR_TAB_READY_TIMEOUT');assert.equal(s.reloads,1);assert.equal(s.captures,0);assert(s.now>=6000&&s.now<=6200);
 const legacy=await fixture(roster[0],'recover',false);assert.equal(legacy.error,warning);assert.equal(legacy.reloads,0);assert.equal(legacy.captures,0);
});
