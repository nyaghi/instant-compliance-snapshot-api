// Real original image packets; modeled renderer/loader scheduling is supplemental only.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const directory='testing/fixtures/nv-decoder-stall-20261223';
const fixtures=JSON.parse(fs.readFileSync(directory+'/source.json','utf8')).cases.concat(JSON.parse(fs.readFileSync('testing/fixtures/post100-20261224/nv-affected-originals.json','utf8')).cases);
const current=fs.readFileSync('deployment/staging_connector/state-snapshot-worker.js','utf8');
const prior=cp.execFileSync('git',['show','ce001f7:deployment/staging_connector/state-snapshot-worker.js'],{encoding:'utf8'});
function setup(source,packet,{stalled=false,veiled=false,loader=true,changed=false,persistent=false,captures=0,spent=0}={}){
 let awake=false,now=1000000,decoderPending=false,releaseDecoder,active=true,shot=0;
 const timers=new Map(),calls=[],diagnostics=[];
 const q=packet.query,url=packet.url,data=fs.readFileSync(directory+'/'+packet.image).toString('base64');
 const metadata={url,document_id:'modeled-own-document',public_text:packet.public_text,source_binding:JSON.stringify(packet.fields),
  source_detail:true,source_fields_visible:true,source_visible:true,source_loading_visible:loader,capture_views:['nv-0'],
  source_view_shape:[0,927,1641,927,10,30,15,130]};
 const job={tab:7,generation:1,registryState:'NV',pending:'q',command:{id:'q',query:q},activeExpiresAt:now+240000,
  snapshotCaptures:captures,requiredCaptureSpentByState:{NV:spent}};
 const c=vm.createContext({URL,Promise,Date:class extends Date{static now(){return now;}},
  P:{TRIAL_ORIGIN:'isolated',sameQuery:(a,b)=>JSON.stringify(a)===JSON.stringify(b)},owned:new Set([7]),isActive:()=>active,
  registryOrigin:()=>new URL(url).origin,wfAwait:(_j,_s,f)=>f(),wfReturn:(_j,_s,v)=>v,wfEvent(){},
  diagnostic:(type,_job,detail)=>diagnostics.push({type,detail}),
  setTimeout:(fn,ms)=>{const id={};timers.set(id,{at:now+ms,fn});return id;},clearTimeout:id=>timers.delete(id),
  chrome:{tabs:{get:async()=>{calls.push('tab');return {url};},sendMessage:async(_id,m)=>{calls.push(m.action);
   const fresh={...metadata,source_loading_visible:loader&&(!awake||persistent),...(changed&&awake?{source_binding:'different-source'}:{})};return m.action==='registry-snapshot-view'?{ok:true,snapshot_metadata:fresh}:fresh;}},
   debugger:{attach:async()=>{},detach:async()=>{calls.push('detach');},sendCommand:async(_t,method,params)=>{
    calls.push(method);if(method==='Runtime.evaluate')return {result:{value:false}};if(method==='Emulation.setFocusEmulationEnabled'){awake=params.enabled;return {};}
    if(method==='Page.getLayoutMetrics')return {cssContentSize:{width:1641,height:927},cssLayoutViewport:{clientWidth:1641,clientHeight:927}};
    if(method==='Page.captureScreenshot'){shot++;return {data};}return {};
   }}},CCOwnedSourcePixels:{capture:async(_tab,options)=>{assert.equal(awake,true);assert.equal(Object.hasOwn(options,'clip'),false);assert.equal(options.captureBeyondViewport,false);shot++;return {data};},nvDetailVeiled:()=>{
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

test('original source images: enable owned rendering before loader wait; keep the existing deadline',async()=>{
 for(const packet of fixtures){
  const before=setup(prior,packet);await before.drain();assert.equal(await before.operation,null);assert.equal(before.shots(),0);
  const after=setup(current,packet);const expiry=after.job.activeExpiresAt;
  for(let i=0;i<100&&!after.settled();i++)await after.advance(80);
  const image=await after.operation;assert.equal(image?.image,after.data);assert.equal(after.job.activeExpiresAt,expiry);
  assert.ok(image.capture_ms<20000);assert.equal(after.calls.at(-1),'detach');assert.ok(!after.job.snapshotCleanupBusy);
 }
});
test('foreign binding, persistent loader and cancellation cannot publish evidence',async()=>{
 for(const options of [{changed:true},{persistent:true},{veiled:true}]){
  const h=setup(current,fixtures[0],options);for(let i=0;i<270&&!h.settled();i++)await h.advance(100);
  assert.equal(await h.operation,null);assert.equal(h.calls.at(-1),'detach');
 }
 const h=setup(current,fixtures[0]);h.cancel();await h.drain();for(let i=0;i<10&&!h.settled();i++)await h.advance(100);
 assert.equal(await h.operation,null);assert.equal(h.shots(),0);
});

test('later Nevada detail keeps its own original pixels inside the unchanged shared clock',async()=>{
 const observed=JSON.parse(fs.readFileSync('testing/fixtures/nv-late-capture-cap-20261229/source.json','utf8')).organizations;
 assert.equal(new Set(observed.map(o=>o.ein)).size,3);
 const ordinals=[...new Set(observed.flatMap(o=>o.late_missing_pixels.map(p=>p.earlier_retained_details)))];
 assert.ok(ordinals.every(n=>n>=4));
 const deployed=cp.execFileSync('git',['show','380fcb0a7a9c29067df22df356c1ce1a849a792a:deployment/staging_connector/state-snapshot-worker.js'],{encoding:'utf8'});
 for(const packet of fixtures){
  const before=setup(deployed,packet,{captures:4});await before.drain();
  assert.equal(await before.operation,null);assert.equal(before.shots(),0);
  for(const count of [...new Set([...ordinals,7,23])]){
   const after=setup(current,packet,{captures:count,spent:10000});const expiry=after.job.activeExpiresAt;
   for(let i=0;i<100&&!after.settled();i++)await after.advance(80);
   assert.equal((await after.operation)?.image,after.data);
   assert.equal(after.job.activeExpiresAt,expiry);assert.ok(after.job.requiredCaptureSpentByState.NV<=20000);
   assert.equal(after.calls.at(-1),'detach');
  }
 }
 for(const options of [{captures:24},{captures:4,spent:20000}]){
  const h=setup(current,fixtures[0],options);await h.drain();assert.equal(await h.operation,null);assert.equal(h.shots(),0);
 }
});
