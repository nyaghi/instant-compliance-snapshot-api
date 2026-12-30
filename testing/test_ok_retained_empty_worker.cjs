// Actual dated source conditions; controlled transport/clock, no live I/O.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),cp=require('node:child_process');
const fixture='testing/fixtures/ok-retained-empty-20261229/';
const cases=JSON.parse(fs.readFileSync(fixture+'source.json')).cases;
const worker='deployment/staging_connector/ok-first-pass-worker.js';
const search='https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
async function replay(source,c,{loading=false,stalled=false,verification=false,freshRows=null}={}){
 let now=1800000000000,submitted=false,rewound=false,removed=0,rewinds=0;const listeners=[];
 const raw=fs.readFileSync(fixture+c.captures[0].file,'utf8');
 const index=Number(raw.match(/<span>(\d+)<\/span>/)[1]);assert(index>1);
 const chrome={runtime:{id:'fixture',onMessage:{addListener:f=>listeners.push(f)}},storage:{session:{get:async()=>({}),remove:async()=>{}}},tabs:{
  create:async()=>({id:9}),get:async()=>({id:9,url:search,status:rewound&&loading?'loading':'complete'}),remove:async()=>removed++,
  sendMessage:async(_,m)=>{
   if(m.command==='submit'){assert.equal(m.term,c.term);submitted=true;return{phase:'dispatched',clicked:now};}
   if(m.command==='first-page'){assert.equal(m.page,index);assert.equal(m.next,1);rewinds++;rewound=true;return{phase:'dispatched',from:index,to:1};}
   assert.equal(m.command,'inspect');
   if(!submitted)return{phase:'name'};
   if(rewound&&!stalled)return verification?{phase:'verification'}:freshRows?{phase:'rows',rows:structuredClone(freshRows),paged:false}:{phase:'empty'};
   return{phase:'empty-paged',pagination:{schema:1,index},paged:true,rows:[]};
  }}};
 vm.runInNewContext(source,{chrome,URL,Date:{now:()=>now},setTimeout:(fn,ms)=>{now+=Math.max(1,ms);queueMicrotask(fn);}});
 const result=await new Promise(resolve=>listeners[0]({action:'ok-first-pass',command:'start',id:'a'.repeat(36),name:c.term,terms:[c.term]},
  {id:'fixture',frameId:0,url:'https://charityclarity-final-four-29-2.onrender.com',tab:{id:42,windowId:2}},resolve));
 assert.equal(removed,1,'Owned tab must close on success or failure');return{result,rewinds};
}
(async()=>{
 const candidate=fs.readFileSync(worker,'utf8'),prior=cp.execFileSync('git',['show','0470b64496102b762141a540bf62d959a7864a98:'+worker],{encoding:'utf8'});
 const results=[];
 for(const c of cases){
  const before=await replay(prior,c);assert.notEqual(before.result.phase,'complete');assert.equal(before.rewinds,0);
  for(const loading of [false,true]){
   const after=await replay(candidate,c,{loading});assert.equal(after.result.phase,'complete',JSON.stringify(after));assert.equal(after.rewinds,1);
   assert.equal(after.result.receipts.length,1);assert.equal(after.result.receipts[0].phase,'empty');assert.equal(after.result.receipts[0].term,c.term);
   assert.equal(after.result.receipts[0].rows.length,0);assert.equal(after.result.receipts[0].paged,false);
   const stalled=await replay(candidate,c,{loading,stalled:true});assert.notEqual(stalled.result.phase,'complete');
   const blocked=await replay(candidate,c,{loading,verification:true});assert.notEqual(blocked.result.phase,'complete');
   // Actual unrelated rows from an existing capture exercise an unpaged
   // page-one response without inventing an organization or negative result.
   const plan=JSON.parse(fs.readFileSync('testing/fixtures/ok-consecutive-pages-20261229/complete-plans.json'))[0];
   const rows=plan.terms[0].pages[0].rows.filter(r=>r.name!==c.term);
   const fresh=await replay(candidate,c,{loading,freshRows:rows});
   assert.equal(fresh.result.phase,'complete');assert.equal(JSON.stringify(fresh.result.receipts[0].rows),JSON.stringify(rows));
   assert.equal(fresh.result.receipts[0].phase,'rows');
  }
  results.push({ein:c.ein,prior_failed:true,candidate_rewinds_before_negative:true,loading_and_stall_and_verification_controls:true});
 }
 console.log(JSON.stringify({real_conditions:results,synthetic_organization_credit:0,owned_tabs_closed:true}));
})().catch(e=>{console.error(e);process.exitCode=1;});
