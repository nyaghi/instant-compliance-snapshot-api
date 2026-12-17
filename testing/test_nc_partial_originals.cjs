const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {test}=require('node:test');
const roster=JSON.parse(fs.readFileSync(process.env.CC_NC_ROSTER500,'utf8'));
assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
const registry=fs.readFileSync('deployment/staging_connector/registry-worker.js','utf8');
const snippet=registry.slice(registry.indexOf('async function registryNorthCarolinaQuery('),registry.indexOf('async function registryGaSearch('));
const worker=fs.readFileSync('deployment/staging_connector/worker.js','utf8');
const continuation=worker.slice(worker.indexOf('  const ncPartialOriginals='),worker.indexOf('\n}',worker.indexOf('  const ncPartialOriginals=')));
const reason='NY_CONNECTOR_REGISTRY_NC_RESULT_COUNT_MISMATCH',base='https://www.sosnc.gov/online_services/search/charities_profile/';
function partial(item,query){return {schema:1,state:'NC',query,complete:false,verification_pending:false,displayed_total:2,
 rows:[1,2,3].map(n=>({'CSL Legal Name':item.name,'CSL Type':'In-Process',Status:'In-Process',License:'','Expiration Date':'',profile_url:base+(90000000+n)})),
 source_url:'https://www.sosnc.gov/online_services/search/Charities_Results'};}
async function fixture(item,mutate,trial=true){
 const query={state:'NC',operation:'search',name:item.name},part=partial(item,query),calls=[],images=[];
 const result={ok:false,reason,nc_partial_candidates:part};if(mutate)mutate(result);
 const job={tab:1,registryState:'NC',activeExpiresAt:300000,command:{id:'bound-search'},generation:1};
 const run=vm.runInNewContext('('+snippet.trim()+')',{Date:{now:()=>0},P:{TRIAL_ORIGIN:trial,sameQuery:(a,b)=>JSON.stringify(a)===JSON.stringify(b)},
  diagnostic(){},owned:new Set([1]),registryStart:()=>'/start',wfAwait:(_,__,fn)=>fn(),wfReturn:(_,__,r)=>r,
  registryReady:async()=>{},registryNavigate:async(_,url)=>{calls.push(url);return {documentId:'doc'};},
  captureStateSnapshot:async(_,q,id)=>{images.push({q,id});return {query:q,image:'fixture'};},
  registryMessage:async(_,m)=>m.action==='registry-nc-form'?{ok:true,phase:'submitted'}:m.action==='registry-nc-rows'?result:
    {ok:true,evidence:{query:m.query,complete:true,fields:{Name:item.name,'Registration #':'',Status:'In-Process',profile_url:m.query.url}}}});
 await run(job,query);return {job,run,query,calls,images,result};
}
test('500 distinct NC inputs: incomplete observed choices bind normal profile commands and original captures without filings or automatic acceptance',async()=>{
 for(const item of roster){const f=await fixture(item);assert.equal(Object.keys(f.job.ncProfiles).length,3);
  assert.equal(f.job.ncPartialProfiles.commandId,'bound-search');
  const closed=[];vm.runInNewContext(continuation,{P:{TRIAL_ORIGIN:true,sameQuery:(a,b)=>JSON.stringify(a)===JSON.stringify(b)},job:f.job,query:f.query,response:f.result,id:'bound-search',close:j=>closed.push(j)});assert.equal(closed.length,0);
  for(let n=1;n<=3;n++){const q={state:'NC',operation:'detail',identifier:'NCAPP-'+(90000000+n),url:base+(90000000+n),history:'profile'};
   f.job.command={id:'profile-'+n};const out=await f.run(f.job,q);assert.equal(out.ok,true);assert.equal(out.evidence.query.identifier,q.identifier);
   assert.equal(f.job.ncProfileSnapshot.commandId,'profile-'+n);assert.equal(f.job.ncProfileSnapshot.snapshot.query.identifier,q.identifier);
  }
  assert.equal(f.images.length,3);assert.equal(f.calls.length,4);assert(f.calls.every(u=>!u.includes('filings')));
  await assert.rejects(()=>f.run(f.job,{operation:'detail',identifier:'NCAPP-90000001',url:base+'99999999',history:'profile'}),/INVALID_SEQUENCE/);
 }
});
test('partial profile admission rejects changed query, source, verification, completeness and protocol; failure-close exception is command and state bound',async()=>{
 const item=roster[0];for(const mutate of [r=>r.reason='OTHER',r=>r.nc_partial_candidates.query={state:'NC',operation:'search',name:'Other'},
  r=>r.nc_partial_candidates.source_url='https://example.invalid',r=>r.nc_partial_candidates.verification_pending=true,
  r=>r.nc_partial_candidates.complete=true,r=>r.nc_partial_candidates.schema=2,r=>r.nc_partial_candidates.rows=[]]){
  const f=await fixture(item,mutate);assert.equal(f.job.ncPartialProfiles,undefined);assert.equal(f.job.ncProfiles,undefined);
 }
 assert.equal((await fixture(item,null,false)).job.ncProfiles,undefined);
 const f=await fixture(item);f.job.registryState='NC';
 for(const change of [j=>j.registryState='MS',j=>j.ncPartialProfiles.commandId='old',j=>j.ncPartialProfiles.query={name:'Other'}]){
  const job=JSON.parse(JSON.stringify(f.job));change(job);let closed=0;
  vm.runInNewContext(continuation,{P:{TRIAL_ORIGIN:true,sameQuery:(a,b)=>JSON.stringify(a)===JSON.stringify(b)},job,query:f.query,response:f.result,id:'bound-search',close:()=>closed++});assert.equal(closed,1);
 }
});
