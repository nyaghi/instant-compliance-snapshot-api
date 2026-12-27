// Actual source rows and detail fields; no names, IDs or EINs are substituted.
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const assert=require('node:assert/strict');
const root=path.join(__dirname,'..');
const cases=JSON.parse(fs.readFileSync(process.env.CC_OK_PRIMARY_CASES||path.join(__dirname,'fixtures/ok-primary-former-name-20261227/source-cases.json'),'utf8'));
const source=process.env.CC_OK_PRIMARY_WORKER?fs.readFileSync(process.env.CC_OK_PRIMARY_WORKER,'utf8'):
 fs.readFileSync(path.join(root,'deployment/staging_connector/ok-first-pass-worker.js'),'utf8');
async function replay(c,change={}){
 const search='https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
 let url=search,submitted=false,closed=0,captured=0;const listeners=[];
 let now=1798390000000;const detail={...structuredClone(c.detail),...change};
 const chrome={runtime:{id:'qa',onMessage:{addListener:fn=>listeners.push(fn)}},storage:{session:{remove:async()=>{},get:async()=>({})}},
  tabs:{create:async()=>({id:9}),get:async()=>({id:9,url,status:'complete'}),remove:async()=>{closed++},
   update:async(id,v)=>{assert.equal(id,9);url=v.url},sendMessage:async(id,m)=>{
    if(id===42)return;
    if(url!==search)return{result:detail};
    if(m.command==='submit'){assert.equal(m.term,c.term);submitted=true;return{phase:'dispatched',clicked:now}}
    assert.equal(m.command,'inspect');return submitted?{phase:'rows',rows:c.rows,paged:c.paged}:{phase:'name'};
   }}};
 vm.runInNewContext(source,{chrome,URL,Date:{now:()=>now},setTimeout:(fn,ms)=>{now+=ms;queueMicrotask(fn)},
  captureOklahomaDetail:async(id,r)=>{assert.equal(id,9);captured++;return{result:r}}});
 const result=await new Promise(resolve=>listeners[0]({action:'ok-first-pass',command:'start',id:'a'.repeat(36),name:c.term,terms:[c.term]},
  {id:'qa',frameId:0,url:'https://charityclarity-final-four-29-2.onrender.com',tab:{id:42,windowId:2}},resolve));
 assert.equal(closed,1,'owned source tab was not cleaned up');return{result,captured};
}
(async()=>{
 for(const c of cases){
  const x=await replay(c);assert.equal(x.result.phase,'detail',c.slug+': '+JSON.stringify(x.result));assert.equal(x.captured,1);
  for(const change of [{identifier:'999'},{url:'https://example.org/record'},{name:c.detail.name+' unrelated'},
   {name_history:[]},{name_history:c.detail.name_history.filter(r=>r.status!=='Former')},
   {name_history:[...c.detail.name_history,{name:'Unrelated legal name',type:'Legal',status:'In use',date:'January 1, 2020'}]}]){
   const altered=await replay(c,change);assert.match(altered.result.error,/differs/,c.slug);assert.equal(altered.captured,0);
  }
  console.log(c.slug+': original current/former source binding and six adverse controls passed');
 }
})().catch(e=>{console.error(e);process.exitCode=1});
