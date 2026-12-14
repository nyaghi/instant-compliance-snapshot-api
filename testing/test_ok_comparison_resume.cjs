const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
const cases=process.env.CC_OK_TEST_ROSTER?JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')):[{name:'Example Charity',ein:'12-3456789'}];

test('retry resumes the unfinished competing filing without searching again',async()=>{
  for(const org of cases){
    const filings=['1234','5678'].map(id=>({name:org.name,id}));
    const attempts=[];let starts=0;
    const env=vm.createContext({document:{documentElement:{dataset:{ccOkSelectedDetail:'1'}}},
      performance,AbortSignal,crypto:require('node:crypto'),setTimeout:()=>1,clearTimeout:()=>{},
      fetch:async(_,opts)=>{
        const body=JSON.parse(opts.body);
        let result;
        if(body.action==='ok-first-start'){starts++;result={id:'signed-run',terms:[org.name],token:'fixture'};}
        else if(!body.outcome.candidate_details)result={phase:'inspect-filings',filings};
        else{assert.deepEqual(body.outcome.candidate_details.map(d=>d.identifier),['1234','5678']);result={state:'OK',ein:org.ein,status:'Current'};}
        return {ok:true,json:async()=>result};
      }});
    vm.runInContext(script,env);
    env.oklahomaMessage=async(cmd,req)=>{
      if(cmd==='start')return {phase:'competing-filings',receipts:[{rows:filings}]};
      assert.equal(cmd,'selected-detail');attempts.push(req.filing);
      if(attempts.length===2)return {phase:'connector-deadline'};
      return {phase:'detail',detail:{identifier:req.filing,name:req.name}};
    };
    const opts={name:org.name,ein:org.ein,aliases:[],credentials:{email:'tester',device_id:'one'}};
    const first=await env.oklahomaLookup(opts);
    assert.equal(first.reason_code,'OK_CONNECTOR_DEADLINE');assert.equal(first.ok_document_retry_id,'signed-run');
    const next=await env.oklahomaLookup({...opts,postRun:true,documentRetryId:first.ok_document_retry_id});
    assert.equal(next.status,'Current');assert.equal(starts,1);assert.deepEqual(attempts,['1234','5678','5678']);
  }
});

test('a missing certificate is read again from the selected filing on the enrolled connector',async()=>{
  for (const org of cases) {
    const id='4312345678', run='fixture-run';
    const calls=[];
    const env=vm.createContext({document:{documentElement:{dataset:{ccOkSelectedDetail:'1'}}},
      performance,AbortSignal,crypto:require('node:crypto'),setTimeout:()=>1,clearTimeout:()=>{},
      fetch:async(_,opts)=>{
        const body=JSON.parse(opts.body);
        const result=body.action==='ok-first-start'?{id:run,terms:[org.name],source_keys:['test-key'],token:'fixture'}:
          {state:'OK',ein:org.ein,...(body.outcome.detail.source_originals?
            {status:'Current'}:{reason_code:'OK_CERTIFICATE_READ_INCOMPLETE'})};
        return {ok:true,json:async()=>result};
      }});
    vm.runInContext(script,env);
    env.oklahomaMessage=async(cmd,req)=>{
      calls.push(cmd);
      assert.equal(req.sourceRun,run);
      assert.equal(req.sourceKeys[0],'test-key');
      const detail={identifier:id,name:org.name};
      if(cmd==='selected-detail'){assert.equal(req.filing,id); detail.source_originals=[{}];}
      return {phase:'detail',detail,receipts:[{rows:[{id,name:org.name}]}]};
    };
    const opts={name:org.name,ein:org.ein,aliases:[],credentials:{email:'tester',device_id:'one'}};
    const first=await env.oklahomaLookup(opts);
    const next=await env.oklahomaLookup({...opts,postRun:true,documentRetryId:first.ok_document_retry_id});
    assert.equal(next.status,'Current');assert.deepEqual(calls,['start','selected-detail']);
  }
});

test('an incomplete certificate on one of two matched filings reopens just that filing',async()=>{
  for(const org of cases){
    const filings=['111','222'].map(id=>({id,name:org.name}));
    const attempts=[];
    let starts=0;
    const env=vm.createContext({document:{documentElement:{dataset:{ccOkSelectedDetail:'1'}}},
      performance,AbortSignal,crypto:require('node:crypto'),setTimeout:()=>1,clearTimeout:()=>{},
      fetch:async(_,opts)=>{
        const body=JSON.parse(opts.body);
        let result;
        if(body.action==='ok-first-start'){
          starts++;result={id:'fixture-run',terms:[org.name],token:'token',source_keys:['fixture-key']};
        }else if(!body.outcome.candidate_details){result={phase:'inspect-filings',filings};}
        else{
          assert.deepEqual(body.outcome.candidate_details.map(d=>d.identifier),['111','222']);
          result={state:'OK',ein:org.ein,...(attempts.length===2?
            {reason_code:'OK_CERTIFICATE_READ_INCOMPLETE',matched_registry_identifier:'222'}:{status:'Current'})};
        }
        return {ok:true,json:async()=>result};
      }});
    vm.runInContext(script,env);
    env.oklahomaMessage=async(cmd,req)=>{
      if(cmd==='start')return {phase:'competing-filings',receipts:[{rows:filings}]};
      assert.equal(cmd,'selected-detail');attempts.push(req.filing);
      return {phase:'detail',detail:{identifier:req.filing,name:req.name}};
    };
    const args={name:org.name,ein:org.ein,aliases:[],credentials:{email:'tester',device_id:'one'}};
    const first=await env.oklahomaLookup(args);
    assert.equal(first.ok_document_retry_id,'fixture-run');
    const retry=await env.oklahomaLookup({...args,postRun:true,documentRetryId:first.ok_document_retry_id});
    assert.equal(retry.status,'Current');assert.equal(starts,1);
    assert.deepEqual(attempts,['111','222','222']);
  }
});

test('a failed row retains its ordered terms through two automatic retries and a manual retry',async()=>{
  for (const org of cases) {
    const alias=org.name+' Outreach';
    const calls=[],dispatches=[];
    let drift=false;
    const env=vm.createContext({performance,AbortSignal,crypto:require('node:crypto'),
      document:{documentElement:{dataset:{}}},fetch:async(_,opts)=>{
        const body=JSON.parse(opts.body);
        assert.equal(body.action,'ok-first-start');
        calls.push(body.alternate_names);
        const terms=drift?[alias,org.name]:[org.name,...body.alternate_names];
        return {ok:true,json:async()=>({id:'fresh-'+calls.length,terms,token:'fixture'})};
      }});
    vm.runInContext(script,env);
    env.oklahomaMessage=async(command,request)=>{
      assert.equal(command,'start');
      dispatches.push({id:request.id,terms:[...request.terms]});
      return {phase:'connector-deadline'};
    };
    const opts={name:org.name,ein:org.ein,aliases:[alias],credentials:{}};
    let row=await env.oklahomaLookup(opts);
    for (const aliases of [[alias],[alias],[]]) {
      row=await env.oklahomaLookup({...opts,aliases,postRun:true,searchPlan:row.ok_search_plan});
      assert.deepEqual([...row.reviewed_alternate_names],[alias]);
    }
    assert.deepEqual(calls,Array.from({length:4},()=>[alias]));
    assert.equal(new Set(dispatches.map(d=>d.id)).size,4);
    assert.ok(dispatches.every(d=>JSON.stringify(d.terms)===JSON.stringify([org.name,alias])));
    drift=true;
    const changed=await env.oklahomaLookup({...opts,postRun:true,searchPlan:row.ok_search_plan});
    assert.equal(changed.success,false);assert.match(changed.comments,/search plan changed/);
    assert.equal(dispatches.length,4);
  }
});
