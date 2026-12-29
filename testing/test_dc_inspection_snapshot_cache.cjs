/* Source-backed transport replay. Browser timing/layout seams are modeled;
   native fields and original saved image bytes are never substituted. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root='deployment/staging_connector/';
const cases=JSON.parse(fs.readFileSync(process.env.CC_DC_INSPECTION_SOURCES||'testing/fixtures/dc-inspection-cache-20261229/cases.json','utf8'));
for(const c of cases)for(const image of Object.values(c.images))if(image.file){const raw=fs.readFileSync(image.file);assert.equal(crypto.createHash('sha256').update(raw).digest('hex'),image.sha256);image.base64=raw.toString('base64');}
async function replay(c){
 let now=(c.request.issued_at+70)*1000,tabNo=900,queries=0,photos=0,nextTimer=0,current=null;
 const tabs=new Set(),attached=new Set(),listeners=new Set(),timers=new Map();
 class Clock extends Date{static now(){return now;}}
 const sender={tab:{id:700,windowId:4},url:'https://charityclarity-final-four-29-2.onrender.com/?collector_layout=duo&aurora_connector_test=background',documentId:'original-document'};
 const emit=(id,method,p)=>{for(const fn of listeners)fn({tabId:id},method,p);};
 const textFor=id=>c.details.find(v=>v.public_text.split('\n').map(v=>v.trim()).includes(id));
 const rail={async acquire(){return{job:{}};},async release(){}};
 const chrome={runtime:{id:'fixture',onMessage:{addListener(){}}},tabs:{get:async id=>({id,windowId:4,url:sender.url}),
  create:async()=>{tabs.add(++tabNo);return{id:tabNo};},remove:async id=>tabs.delete(id)},
  debugger:{onEvent:{addListener:f=>listeners.add(f),removeListener:f=>listeners.delete(f)},
   attach:async t=>attached.add(t.tabId),detach:async t=>attached.delete(t.tabId),
   async sendCommand(t,method,p={}){
    assert.ok(attached.has(t.tabId));
    if(method==='Network.getResponseBody')return{body:JSON.stringify({succeeded:true,messages:[],data:{licensingResults:[current],businessResults:[]}}),base64Encoded:false};
    if(method!=='Runtime.evaluate')return{};
    if(p.expression==='document.hasFocus()')return{result:{value:false}};
    if(p.awaitPromise&&p.expression.includes('requestAnimationFrame'))return{result:{value:true}};
    const a=JSON.parse(p.expression.slice(p.expression.lastIndexOf(')(')+2,-2));let value;
    if(a.d){const detail=textFor(a.d.identifier);value={url:detail.url,text:detail.public_text,ready:'complete',capture_fit:{ok:true},position:{x:0,y:0,width:1280,content:[]}};}
    else if(a.phase==='type')value={next:'fill'};
    else if(a.phase==='fill')value={next:'submit'};
    else if(a.phase==='submit'){
     current=c.rows.find(r=>r.licenseNumber===a.query);assert.ok(current,'Actual search row absent');queries++;
     const requestId='native-'+queries;
     emit(t.tabId,'Network.requestWillBeSent',{requestId,request:{url:'https://corponlineapi.dlcp.dc.gov/api/combinationsearch/get-business-license-details',method:'POST',postData:JSON.stringify({searchType:'LicenseNumber',searchValue:a.query,matchType:'Exact'})}});
     emit(t.tabId,'Network.responseReceived',{requestId,response:{status:200}});emit(t.tabId,'Network.loadingFinished',{requestId});value={next:'response'};
    }else if(['licensing','rows'].includes(a.phase))value={next:'detail'};
    else if(a.phase==='detail')value=textFor(a.target.identifier);
    else value={waiting:true};
    return{result:{value:JSON.stringify(value)}};
   }}};
 const context=vm.createContext({module:{exports:{}},chrome,CCSourceRail:rail,auroraBackgroundTrial:()=>true,Date:Clock,URL,Uint8Array,TextDecoder,atob,AbortController,
  setTimeout(fn,ms){const id=++nextTimer;timers.set(id,fn);if(ms===100)queueMicrotask(()=>{if(timers.delete(id)){now+=100;fn();}});return id;},clearTimeout:id=>timers.delete(id),
  CCOwnedSourcePixels:{async capture(){photos++;now+=200;const original=c.images[current.licenseNumber];if(!original)throw Error('No original source image for unselected detail');return{data:original.base64};}}});
 vm.runInContext(fs.readFileSync(root+'dc-boss-discovery.js','utf8'),context);const discovery=context.module.exports;
 vm.runInContext(fs.readFileSync(root+'dc-boss-source.js','utf8'),context);const source=context.module.exports;
 const observed=await discovery.capture(c.request,sender,new AbortController().signal);
 assert.equal(observed.ok,true,JSON.stringify({ein:c.ein,reason:observed.reason}));assert.equal(tabs.size,0);assert.equal(attached.size,0);assert.equal(listeners.size,0);
 now=(c.request.issued_at+92)*1000;
 for(const [identifier,image]of Object.entries(c.images)){
  const detail=textFor(identifier),lines=detail.public_text.split('\n').map(s=>s.trim()).filter(Boolean),field=k=>lines[lines.indexOf(k)+1];
  const date=/^(\d\d)\/(\d\d)\/(\d{4})$/.exec(field('Expiration Date')||'');
  const d={state:'DC',operation:'detail',deadline_schema:1,inspection_snapshot_schema:1,archive_expires_at:c.request.issued_at+120,
   ein:c.ein,run_id:c.request.run_id,issued_at:c.request.issued_at,expires_at:c.request.expires_at,url:c.request.url,
   identifier,name:c.rows.find(r=>r.licenseNumber===identifier).licenseeName,raw_status:field('License Status'),expiration:date?`${date[3]}-${date[1]}-${date[2]}`:''};
  for(const changed of [{ein:'999999999'},{run_id:'b'.repeat(32)},{raw_status:'WRONG'},{name:'Unrelated entity'}])
   assert.equal(discovery.takeInspectedSnapshot({...d,...changed},sender),null);
  assert.equal(discovery.takeInspectedSnapshot(d,{...sender,documentId:'another-document'}),null);
  const before=queries,payload=await source.capture(d,sender,new AbortController().signal);
  assert.equal(payload.ok,true,JSON.stringify({ein:c.ein,identifier,payload}));assert.equal(queries,before,'Archival must not search again');
  assert.equal(payload.timing.inspection_snapshot_reused,true);assert.ok(payload.captured_at<d.expires_at);
  assert.equal(crypto.createHash('sha256').update(Buffer.from(payload.image,'base64')).digest('hex'),image.sha256);
  assert.equal(discovery.takeInspectedSnapshot(d,sender),null,'A capture is consumed once');
 }
 return{ein:c.ein,queries,photos,native_images:Object.keys(c.images).length,passed:true};
}
(async()=>{const results=[];for(const c of cases)results.push(await replay(c));
 const result={mode:'Offline own-source inspection/image replay; controlled late acknowledgement and modeled browser seams, not fresh source screenshots',distinct:new Set(results.map(r=>r.ein)).size,results};
 if(process.env.CC_DC_INSPECTION_REPORT)fs.writeFileSync(process.env.CC_DC_INSPECTION_REPORT,JSON.stringify(result,null,2));
 console.log(JSON.stringify({distinct:result.distinct,passed:results.length,native_images:results.reduce((n,r)=>n+r.native_images,0)}));
})().catch(e=>{console.error(e);process.exitCode=1;});
