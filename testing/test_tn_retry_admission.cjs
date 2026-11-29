const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const [asset, roster] = process.argv.slice(2);
const source = fs.readFileSync(asset, 'utf8');
const cases = JSON.parse(fs.readFileSync(roster, 'utf8'));
assert.equal(new Set(cases.map(row => row.ein.replace(/\D/g, ''))).size, 100);

async function lookup(org, scenario) {
  let now = 0;
  const scheduled = new Map();
  const deadline = (fn, ms) => {
    const id = Symbol(); scheduled.set(id, {at: now + ms, fn}); return id;
  };
  const advance = ms => {
    const end = now + ms;
    while (scheduled.size) {
      const [id,event] = [...scheduled].sort((a,b)=>a[1].at-b[1].at)[0];
      if (event.at > end) break;
      now = event.at; scheduled.delete(id); event.fn();
    }
    now = end;
  };
  const timer = (fn,ms) => {
    const id=deadline(fn,ms);
    if (ms===3000) queueMicrotask(()=>advance(ms));
    return id;
  };
  const window = {};
  const controller = new AbortController();
  const timeouts = {any: keys=>AbortSignal.any(keys),timeout: ms=>{
    const c=new AbortController(); deadline(()=>c.abort(new DOMException('Timeout','TimeoutError')),ms);return c.signal;
  }};
  const location={origin:'https://fixture-final-four.onrender.com', pathname:'/', search:''};
  vm.runInNewContext(source,{window,location,URLSearchParams,crypto,AbortController,AbortSignal:timeouts,
    DOMException,performance:{now:()=>now},setTimeout:timer,clearTimeout:id=>scheduled.delete(id)});
  let calls=0, started=0, stopped=false;
  const ready={state:'TN',status:org.status,success:true,evidence_url:'fixture.pdf'};
  const first={state:'TN',status:'Review required',success:false,source_note:'First search incomplete.',
    lab_diagnostic:{code:scenario==='verification'?'NY_CONNECTOR_TN_VERIFICATION_PENDING':'NY_CONNECTOR_TAB_READY_TIMEOUT',pending_operation:'search',completed_count:0}};
  const out = await window.CCOptimized.run({name:org.name,ein:org.ein,aliases:[org.name],mode:'standard',
    states:['TN'],signal:controller.signal,apiBase:location.origin,credentials:{},externalLookup: async(state,names,signal,admit,reportSearch)=>{
      calls++;
      if(calls===1){advance(55000);return scenario==='healthy'?ready:first;}
      if(scenario==='cancel'){controller.abort();signal.throwIfAborted();}
      if(scenario==='verification')assert.equal(admit,undefined);
      const delay=scenario==='queued'?60000:scenario==='late-callback'?23000:500;
      if(scenario==='queued'){
        while(!signal.aborted && now<120000)advance(1000);
        stopped=signal.aborted;signal.throwIfAborted();
      } else if(scenario==='late-callback'){now+=delay;} else advance(delay);
      admit?.(); signal.throwIfAborted();started++;
      if(scenario==='partial'){
        for(const name of [org.name,org.name,org.name+' INC'])reportSearch(name);
        advance(120000);signal.throwIfAborted();
      }
      advance(scenario==='slow-admitted'?50000:3000);
      signal.throwIfAborted();return ready;
    }});
  return {row:out[0],calls,started,stopped,now,trace:window.__CCLabStateTrace};
}
(async()=>{
  for(const row of cases){
    for(const kind of ['healthy','queued','late-callback','admitted','slow-admitted','verification']){
      const r=await lookup(row,kind);
      if(kind==='queued'||kind==='late-callback'){
        assert.equal(r.row.success,false);assert.equal(r.started,0);assert.match(r.row.comments,/retry could not start/);
        assert.equal(r.trace.filter(t=>t.stage==='Tennessee retry admission expired').length,1);
        if(kind==='queued'){assert.equal(r.stopped,true);assert.equal(r.now,80000);}
      }else{
        assert.equal(r.row.status,row.status);assert.equal(r.row.evidence_url,'fixture.pdf');
        assert.equal(r.calls,kind==='healthy'?1:2);
      }
    }
    const partial=await lookup(row,'partial');
    assert.equal(partial.row.success,false);
    assert.equal(partial.row.status_reason,'NY_CONNECTOR_TN_RETRY_INCOMPLETE');
    assert.equal(partial.row.lab_diagnostic.completed_count,2);
    assert.equal(partial.row.queries_attempted[0].query.name,row.name);
    assert.doesNotMatch(partial.row.comments,/did not open/);
    const cancelled=await lookup(row,'cancel'); assert.equal(cancelled.row,undefined);
  }
  console.log('PASS: 100 distinct recorded organizations, 800 scenarios');
})().catch(err=>{console.error(err);process.exitCode=1});


