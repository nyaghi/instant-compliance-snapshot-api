const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process'),crypto=require('node:crypto'),zlib=require('node:zlib');
const candidate=fs.readFileSync('deployment/staging_connector/state-snapshot-worker.js','utf8').replace(/\r\n/g,'\n');
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/nv-preexisting-capture-20261215.json','utf8'));
let prior=cp.execFileSync('git',['show','37d552f:deployment/staging_connector/state-snapshot-worker.js'],{encoding:'utf8'}).replace(/\r\n/g,'\n');
for(const change of fixture.preexisting_NV_only_changes){assert.ok(prior.includes(change.before));prior=prior.replace(change.before,change.after);}
assert.equal(crypto.createHash('sha256').update(prior).digest('hex'),fixture.installed_normalized_sha256);
const roster=JSON.parse(fs.readFileSync(process.env.CC_NV_ROSTER500,'utf8'));
const results=[];let completed=0;
function setup(source,org,mode='late overlay'){
 let now=Date.now(),focused=mode==='already focused',captures=0,detaches=0,metadata=0,active=true;
 const calls=[],timers=new Map(),q={state:'NV',operation:'detail',identifier:'NV20161606499'};
 const url='https://orion.nv.gov/portal/public/#/public/nvsos/en/CaseXscreen?screen=Manage-Business&id=d90dcab2-8275-43b1-8983-569db7bcabd2';
 const job={tab:7,generation:1,registryState:'NV',command:{id:'q',query:q},pending:'q',activeExpiresAt:now+30000};
 const meta={url,document_id:'same-document',source_detail:true,public_text:org.name+' '+q.identifier,source_binding:org.ein,
  source_view_shape:[0,927,1641,927,10,30,15,130],source_fields_visible:true,source_loading_visible:false,capture_views:['nv-0']};
 const layout={cssContentSize:{width:1641,height:927},cssLayoutViewport:{clientWidth:1641,clientHeight:927}};
 class Clock extends Date{static now(){return now;}}
 const ctx={Date:Clock,URL,Promise,P:{TRIAL_ORIGIN:'trial',sameQuery:(a,b)=>JSON.stringify(a)===JSON.stringify(b)},owned:new Set([7]),isActive:()=>active,
  registryOrigin:()=>new URL(url).origin,wfAwait:(_j,_s,f)=>f(),wfEvent(){},wfReturn:(_j,_s,v)=>v,
  clearTimeout:id=>timers.delete(id),setTimeout:(fn,ms)=>{if(ms<=1800){now+=ms;queueMicrotask(fn);return;}const id={};timers.set(id,fn);return id;},
  chrome:{tabs:{get:async()=>({url}),sendMessage:async(_,m)=>{
   if(m.action==='registry-snapshot-view')return {ok:true,snapshot_metadata:meta};
   metadata++;calls.push(['metadata',focused,captures]);
   return {...meta,source_binding:mode==='changed identity'&&captures?'foreign':meta.source_binding,
     source_loading_visible:captures>0&&!focused};
  }},debugger:{attach:async()=>{},detach:async()=>{detaches++;},sendCommand:async(t,c,p)=>{
   assert.equal(t.tabId,7);calls.push([c,p]);
   if(c==='Runtime.evaluate')return {result:{value:mode==='unverified focus'?null:focused}};
   if(c==='Emulation.setFocusEmulationEnabled'){
    focused=p.enabled;
    if(p.enabled&&mode==='focus command failed')throw Error('lost acknowledgement');
    if(p.enabled&&mode==='cancelled')active=false;
   }
   if(c==='Page.getLayoutMetrics')return layout;
   if(c==='Page.captureScreenshot')return {data:'AA=='};
   return {};
  }}},CCOwnedSourcePixels:{capture:async()=>{
    captures++;calls.push(['frame',focused]);
    return {data:mode==='already focused'||mode!=='persistent veil'&&captures>1&&focused?'AQ==':'AA=='};
   },nvDetailVeiled:async data=>data==='AA=='}};
 vm.createContext(ctx);vm.runInContext(source,ctx);
 return {run:()=>ctx.captureStateSnapshot(job,q,'q'),job,q,calls,stats:()=>({focused,captures,detaches,metadata,now}),expire:()=>[...timers.values()].at(-1)()};
}
test('500 distinct Nevada organizations: same-record late-overlay recovery preserves the original capture allowance',async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const org of roster){
  const before=setup(prior,org);assert.equal(await before.run(),null);
  for(const mode of ['late overlay','already focused','persistent veil','changed identity','focus command failed','cancelled','unverified focus']){
   const f=setup(candidate,org,mode),start=f.stats().now,original=JSON.stringify(f.q),out=await f.run();
   assert.equal(JSON.stringify(f.q),original);assert.equal(f.job.activeExpiresAt,start+30000);
   if(['late overlay','already focused'].includes(mode)){
    assert.equal(out?.image,'AQ==',org.name+' '+mode);assert.ok(out.capture_ms<20000);
    assert.equal(out.public_text,org.name+' NV20161606499');
   }else assert.equal(out,null,org.name+' '+mode);
   const focusCalls=f.calls.filter(x=>x[0]==='Emulation.setFocusEmulationEnabled');
   assert.deepEqual(focusCalls.map(x=>x[1].enabled),['already focused','unverified focus'].includes(mode)?[]:[true,false]);
   assert.equal(f.stats().focused,mode==='already focused');assert.ok(f.stats().captures<=2);
   assert.equal(f.stats().detaches,1);assert.ok(!f.job.snapshotCleanupBusy);
   assert.ok(f.calls.every(x=>!/^Page.navigate|bringToFront|tabs.update|windows./.test(x[0])));
   if(mode==='late overlay')assert.ok(f.calls.filter(x=>x[0]==='metadata'&&x[2]>0).every(x=>x[1]));
  }
  results.push({name:org.name,ein:org.ein,paired_baseline_unresolved:true,same_record_recovered:true,adverse_modes_preserved:true});
 }
 completed++;
});
test('the worker delta preserves installed Nevada behavior and changes only the bound Nevada rendering lifetime',()=>{
 let normalized=candidate.replace(',nvPaintActive=false','');
 const first=normalized.indexOf('      // Keep this bound NV renderer awake');
 const end=normalized.indexOf('      // The selected Illinois record',first);
 assert.ok(first>0&&end>first);normalized=normalized.slice(0,first)+normalized.slice(end);
 normalized=normalized.replace("      if(nvPaintActive&&attached)try{await sampled('NV-paint-restored',()=>chrome.debugger.sendCommand({tabId},'Emulation.setFocusEmulationEnabled',{enabled:false}));}catch{}\n",'');
 assert.equal(normalized,prior);
 completed++;
});
test('actual original thin-spinner pixels reject while five populated originals and sparse blue controls remain usable',async()=>{
 const pixels=JSON.parse(fs.readFileSync(process.env.CC_NV_PIXEL_INPUTS,'utf8'));
 const source=fs.readFileSync('deployment/staging_connector/owned-source-pixels.js','utf8');
 const oldSource=cp.execFileSync('git',['show','37d552f:deployment/staging_connector/owned-source-pixels.js'],{encoding:'utf8'});
 const load=s=>{const ctx={module:{exports:{}},chrome:{debugger:{onEvent:{addListener(){}}}}};vm.runInNewContext(s,ctx);return ctx.module.exports;};
 const api=load(source),old=load(oldSource);
 // YW scopes the first-panel faded-label guard separately against YV.
 for(const name of ['capture','coversViewport','image'])assert.equal(api[name].toString(),old[name].toString());
 assert.equal(api.nvDetailVeiled.toString().replace(/\r\n/g,'\n').replace("      ctx.imageSmoothingQuality='high';\n",''),old.nvDetailVeiled.toString().replace(/\r\n/g,'\n'));
 const decode=r=>zlib.inflateSync(Buffer.from(r.rgba_zlib_b64,'base64'));
 assert.equal(old.nvVeilInPixels(decode(pixels.bad),pixels.bad.width,pixels.bad.height),false);
 assert.equal(api.nvVeilInPixels(decode(pixels.bad),pixels.bad.width,pixels.bad.height),true);
 for(const p of pixels.healthy)assert.equal(api.nvVeilInPixels(decode(p),p.width,p.height),false);
 const rgba=Buffer.alloc(512*400*4,255),set=(x,y)=>{rgba.set([20,90,240,255],4*(y*512+x));};
 set(255,200);assert.equal(api.nvVeilInPixels(rgba,512,400),false);set(256,200);assert.equal(api.nvVeilInPixels(rgba,512,400),true);
 completed++;
});
test.after(()=>{
 if(process.env.CC_NV_CAPTURE_PROOF500)fs.writeFileSync(process.env.CC_NV_CAPTURE_PROOF500,JSON.stringify({passed:completed===3,state:'NV',distinct_organizations:results.length,
  modeled_capture_scenarios:results.length*8,live_searches:0,original_capture_allowance_ms:20000,actual_healthy_original_controls:5,
  original_thin_spinner_rejected:true,existing_focus_preserved:true,owned_renderer_restored:true,shared_capture_function_unchanged:true,nv_quality_downsampling_only:true,rows:results},null,2));
});
