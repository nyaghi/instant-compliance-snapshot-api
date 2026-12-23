// Original image packets; deterministic native callback stalls are supplemental controls.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const directory='testing/fixtures/nv-decoder-stall-20261223';
const fixtures=JSON.parse(fs.readFileSync(directory+'/source.json','utf8')).cases;
const current=fs.readFileSync('deployment/staging_connector/state-snapshot-worker.js','utf8');
const prior=cp.execFileSync('git',['show','79f889b:deployment/staging_connector/state-snapshot-worker.js'],{encoding:'utf8'});
function setup(source,packet,{stalled=true,veiled=false}={}){
 let now=1000000,decoderPending=false,releaseDecoder,active=true,shot=0;
 const timers=new Map(),calls=[],diagnostics=[];
 const q=packet.query,url=packet.url,data=fs.readFileSync(directory+'/'+packet.image).toString('base64');
 const metadata={url,document_id:'modeled-own-document',public_text:packet.public_text,source_binding:JSON.stringify(packet.fields),
  source_detail:true,source_fields_visible:true,source_visible:true,source_loading_visible:false,capture_views:['nv-0'],
  source_view_shape:[0,927,1641,927,10,30,15,130]};
 const job={tab:7,generation:1,registryState:'NV',pending:'q',command:{id:'q',query:q},activeExpiresAt:now+240000};
 const c=vm.createContext({URL,Promise,Date:class extends Date{static now(){return now;}},
  P:{TRIAL_ORIGIN:'isolated',sameQuery:(a,b)=>JSON.stringify(a)===JSON.stringify(b)},owned:new Set([7]),isActive:()=>active,
  registryOrigin:()=>new URL(url).origin,wfAwait:(_j,_s,f)=>f(),wfReturn:(_j,_s,v)=>v,wfEvent(){},
  diagnostic:(type,_job,detail)=>diagnostics.push({type,detail}),
  setTimeout:(fn,ms)=>{const id={};timers.set(id,{at:now+ms,fn});return id;},clearTimeout:id=>timers.delete(id),
  chrome:{tabs:{get:async()=>{calls.push('tab');return {url};},sendMessage:async(_id,m)=>{calls.push(m.action);
   return m.action==='registry-snapshot-view'?{ok:true,snapshot_metadata:metadata}:{...metadata};}},
   debugger:{attach:async()=>{},detach:async()=>{calls.push('detach');},sendCommand:async(_t,method)=>{
    calls.push(method);if(method==='Runtime.evaluate')return {result:{value:true}};
    if(method==='Page.getLayoutMetrics')return {cssContentSize:{width:1641,height:927},cssLayoutViewport:{clientWidth:1641,clientHeight:927}};
    if(method==='Page.captureScreenshot'){shot++;return {data};}return {};
   }}},CCOwnedSourcePixels:{capture:async()=>{shot++;return {data};},nvDetailVeiled:()=>{
    decoderPending=true;
    return stalled?new Promise(resolve=>{releaseDecoder=resolve;}):Promise.resolve(veiled);
   }}});
 vm.runInContext(source,c);
 const prepared={command_id:'q',query:q,document_id:metadata.document_id,metadata,observed_at:now};
 let settled=false,value;
 const operation=c.captureStateSnapshot(job,q,'q',prepared).then(v=>{settled=true;value=v;return v;});
 const drain=async()=>{for(let i=0;i<150;i++)await Promise.resolve();};
 const advance=async(ms)=>{now+=ms;for(const [id,t] of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await drain();};
 return {job,calls,diagnostics,data,operation,drain,advance,
  pending:()=>decoderPending,settled:()=>settled,value:()=>value,
  release:async()=>{releaseDecoder?.(false);await drain();},cancel:()=>{active=false;job.closed=true;},shots:()=>shot,
  async ready(){for(let n=0;n<100&&!decoderPending&&!settled;n++)await advance(40);assert.ok(decoderPending,'Actual capture reached native image inspection');}};
}
test('three original packets: a stalled renderer decoder no longer spends the whole capture allowance',async()=>{
 for(const packet of fixtures){
  const before=setup(prior,packet);await before.ready();await before.advance(20001);
  assert.equal(await before.operation,null);assert.ok(before.job.requiredCaptureSpentByState.NV>=20000);
  await before.release();
  const after=setup(current,packet);const expiry=after.job.activeExpiresAt;await after.ready();await after.advance(1001);
  assert.ok(after.settled());const image=await after.operation;assert.equal(image.image,after.data,'Original bytes are unchanged');
  assert.ok(image.capture_ms<20000);assert.equal(after.job.activeExpiresAt,expiry);
  assert.ok(!after.job.snapshotCleanupBusy);assert.ok(after.diagnostics.some(d=>d.detail.includes('deferred-to-master')));
  const count=after.calls.length;await after.release();assert.equal(after.calls.length,count,'Late pure decoder completion cannot touch the source');
 }
});
test('normal quality decisions keep the existing clear and veiled-frame behavior',async()=>{
 for(const packet of fixtures){
  const healthy=setup(current,packet,{stalled:false});await healthy.ready();await healthy.drain();
  assert.equal((await healthy.operation).image,healthy.data);
  const veiled=setup(current,packet,{stalled:false,veiled:true});await veiled.ready();
  for(let i=0;i<80&&!veiled.settled();i++)await veiled.advance(100);
  assert.equal(await veiled.operation,null);
 }
});
test('cancellation during decoding cannot send later metadata commands or publish pixels',async()=>{
 const h=setup(current,fixtures[0]);await h.ready();h.cancel();const old=h.calls.length;
 await h.release();assert.equal(await h.operation,null);
 assert.ok(h.calls.slice(old).every(method=>method==='detach'));
});
