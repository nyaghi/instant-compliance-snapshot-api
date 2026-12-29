// Real source fields/pages; navigation and clocks modeled locally. No live I/O.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),cp=require('node:child_process');
const plans=JSON.parse(fs.readFileSync('testing/fixtures/ok-consecutive-pages-20261229/complete-plans.json','utf8'));
const workerPath='deployment/staging_connector/ok-first-pass-worker.js';
const search='https://business.sos.ok.gov/corp/charityInquiryFind.aspx',origin='https://charityclarity-final-four-29-2.onrender.com';
async function replay(source,plan,{stall=false,loadingPager=false,retainedResults=false}={}){
 let now=1800000000000,term=0,page=1,submitted=false,removed=0,rewinds=0,advances=0,pagerLoading=false;const listeners=[];
 const chrome={runtime:{id:'fixture',onMessage:{addListener:f=>listeners.push(f)}},storage:{session:{get:async()=>({}),remove:async()=>{}}},tabs:{
  create:async()=>({id:9}),get:async()=>({id:9,url:search,status:pagerLoading?'loading':'complete'}),remove:async()=>removed++,
  update:async(_,p)=>{assert.equal(p.url,search);if(!retainedResults){term++;submitted=false;}pagerLoading=false;},
  sendMessage:async(id,m)=>{
   if(id!==9)return;
   if(m.command==='reset-search'){assert(submitted);term++;submitted=false;pagerLoading=true;return{phase:'dispatched'};}
   if(m.command==='submit'){assert.equal(m.term,plan.terms[term].term);submitted=true;pagerLoading=false;page=term===0?plan.initial_retained_page:1;now+=100;return{phase:'dispatched',clicked:now};}
   if(m.command==='first-page'){assert.equal(m.page,page);rewinds++;page=1;pagerLoading=loadingPager;return{phase:'dispatched',from:m.page,to:1};}
   if(m.command==='next-page'){assert.equal(m.page,page);assert.equal(m.next,page+1);advances++;pagerLoading=loadingPager;if(!stall)page++;now+=100;return{phase:'dispatched',from:m.page,to:m.next};}
   assert.equal(m.command,'inspect');
   if(!submitted)return{phase:'name'};
   const t=plan.terms[term],p=t.pages[page-1];assert(p);
   return{phase:'rows',rows:structuredClone(p.rows),paged:t.pages.length>1,...(t.pages.length>1?{pagination:{schema:1,index:p.index,has_next:p.has_next,next_page:p.next_page}}:{})};
  }}};
 vm.runInNewContext(source,{chrome,URL,Date:{now:()=>now},setTimeout:(fn,ms)=>{now+=Math.max(1,ms);queueMicrotask(fn);}});
 const result=await new Promise(resolve=>listeners[0]({action:'ok-first-pass',command:'start',id:'a'.repeat(36),name:plan.name,terms:plan.terms.map(t=>t.term)},
  {id:'fixture',frameId:0,url:origin,tab:{id:42,windowId:2}},resolve));
 assert.equal(removed,1,'Owned source tab must be cleaned up');
 return{ein:plan.ein,name:plan.name,result,mode:'Actual native source rows through worker; controlled transport clock, not live run timing',observed_clock:now/1000,rewinds,advances};
}
(async()=>{
 const candidate=fs.readFileSync(workerPath,'utf8'),prior=cp.execFileSync('git',['show','3334d9d05244d8f61b7081850c2fc70905011ab7:'+workerPath],{encoding:'utf8'}),reports=[];
 for(const plan of plans){
  const before=await replay(prior,plan),after=await replay(candidate,plan);
  assert.equal(after.result.phase,'complete',JSON.stringify(after.result));assert.equal(after.result.receipts.length,3);
  for(let i=0;i<3;i++){
   const wanted=plan.terms[i].pages.flatMap(p=>p.rows);
   assert.equal(JSON.stringify(after.result.receipts[i].rows),JSON.stringify(wanted),'Every actual page must survive');
   if(plan.terms[i].pages.length>1)assert.equal(after.result.receipts[i].pages.length,plan.terms[i].pages.length);
  }
  assert(before.result.receipts.some((r,i)=>r.rows.length<plan.terms[i].pages.flatMap(p=>p.rows).length),'Prior worker must reproduce omitted-page failure');
  if(plan.initial_retained_page>1)assert.equal(after.rewinds,1);
  const stalled=await replay(candidate,plan,{stall:true});assert(stalled.result.phase!=='complete'||stalled.result.receipts.some((r,i)=>r.rows.length<plan.terms[i].pages.flatMap(p=>p.rows).length));
  const deployed=cp.execFileSync('git',['show','380fcb0a7a9c29067df22df356c1ce1a849a792a:'+workerPath],{encoding:'utf8'});
  const loadingBefore=await replay(deployed,plan,{loadingPager:true}),loadingAfter=await replay(candidate,plan,{loadingPager:true});
  assert(loadingBefore.result.phase!=='complete'||loadingBefore.result.receipts.some((r,i)=>r.rows.length<plan.terms[i].pages.flatMap(p=>p.rows).length),'Deployed worker must reproduce readable-grid/loading-tab stall');
  assert.equal(loadingAfter.result.phase,'complete');
  for(let i=0;i<3;i++)assert.equal(JSON.stringify(loadingAfter.result.receipts[i].rows),JSON.stringify(plan.terms[i].pages.flatMap(p=>p.rows)));
  const loadingStalled=await replay(candidate,plan,{loadingPager:true,stall:true});
  assert(loadingStalled.result.phase!=='complete'||loadingStalled.result.receipts.some((r,i)=>r.rows.length<plan.terms[i].pages.flatMap(p=>p.rows).length));
  const deployed160=cp.execFileSync('git',['show','063eaa1cc738e1c428fac2f83c821c7a50e468b3:'+workerPath],{encoding:'utf8'});
  const retainedBefore=await replay(deployed160,plan,{retainedResults:true}),retainedAfter=await replay(candidate,plan,{retainedResults:true});
  assert.notEqual(retainedBefore.result.phase,'complete','Prior worker must fail when same-URL navigation retains the posted grid');
  assert.equal(retainedAfter.result.phase,'complete');
  for(let i=0;i<3;i++)assert.equal(JSON.stringify(retainedAfter.result.receipts[i].rows),JSON.stringify(plan.terms[i].pages.flatMap(p=>p.rows)));
  reports.push({before,after,stalled,loadingBefore,loadingAfter,loadingStalled,retainedBefore,retainedAfter});
 }
 if(process.env.CC_OK_COMPLETE_PLAN_REPORT)fs.writeFileSync(process.env.CC_OK_COMPLETE_PLAN_REPORT,JSON.stringify(reports,null,2));
 console.log(JSON.stringify({distinct:reports.length,passed:reports.length,sourcePages:plans.reduce((n,p)=>n+p.terms.reduce((s,t)=>s+t.pages.length,0),0),priorOmissionReproduced:true,ownedTabsClosed:true}));
})().catch(e=>{console.error(e);process.exitCode=1;});
