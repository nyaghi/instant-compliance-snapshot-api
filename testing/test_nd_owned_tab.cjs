const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

test('release only owned North Dakota source tabs on the exact public page',async()=>{
  const src=fs.readFileSync(path.join(__dirname,'../deployment/staging_connector/worker.js'),'utf8');
  const body=src.slice(src.indexOf('async function removeOwned('),src.indexOf('const boot ='));
  const owned=new Set(), urls=new Map(), removed=[];
  const context={owned,URL,P:{TRIAL_ORIGIN:true},ownedCleanupRetries:new Map(),saveRuntime:async()=>{},
    chrome:{tabs:{get:async id=>({url:urls.get(id)}),remove:async id=>removed.push(id)}}};
  const release=vm.runInNewContext(body+'\nremoveOwned',context);
  const source='https://firststop.sos.nd.gov/search/charitable';
  for(let id=0;id<100;id++){
    owned.add(id);urls.set(id,source);await release(id);
  }
  urls.set(200,source);await release(200);
  owned.add(201);urls.set(201,source+'?other=1');await release(201);
  owned.add(202);urls.set(202,'https://firststop.sos.nd.gov/login');await release(202);
  assert.deepEqual(removed,Array.from({length:100},(_,id)=>id));
});
