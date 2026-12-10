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
