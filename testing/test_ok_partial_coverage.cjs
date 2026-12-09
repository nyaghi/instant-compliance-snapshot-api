const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
test('retain completed Oklahoma pages and distinguish declined, unsent and unavailable searches', async () => {
  const roster = process.env.CC_OK_TEST_ROSTER
    ? JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')) : [{name:'Example',ein:'123456789'}];
  for (const org of roster) {
    const terms = [org.name, org.name+' alternate', org.name+' other'];
    for(const [completed, attempts, reason] of [[0,1,'verification'],[1,1,'verification'],[2,0,'deadline']]) {
      const obs = Array.from({length:completed},()=>({clicks:1,clicked:10,read:25,lastPhase:'rows'}));
      obs.push({clicks:attempts,lastPhase:reason==='verification'?'verification':'waiting'});
      const payload = {firstSearch:{...obs[0],following:obs.slice(1)}, ...(reason==='deadline'
        ? {error:'Oklahoma did not finish loading the search form within the lookup deadline.'}
        : {phase:'source-unavailable',at:'search results',progress:{declined:true},error:'Search declined.'})};
      let receive;
      const origin='https://charityclarity-final-four-29-2.onrender.com';
      const window={addEventListener:(_,fn)=>{receive=fn;},removeEventListener(){},postMessage(req){
        receive({source:window,origin,data:{callId:req.callId,channel:'cc-ok-first-response',response:payload}});
      }};
      const env=vm.createContext({window,location:{origin},performance:{now:()=>0},crypto:{randomUUID:()=>'test'},setTimeout,clearTimeout});
      vm.runInContext(source,env);
      const res=await env.oklahomaMessage('start',{terms});
      assert.equal(res.phase,'partial');assert.equal(res.term,terms[completed]);assert.equal(res.reason,reason);
      assert.equal(res.submitted,!!attempts);assert.deepEqual(Array.from(res.pages,p=>p.term),terms.slice(0,completed));
    }
  }
});
