// Original organization-specific cards; controlled Chrome transport is not live QA.
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),cp=require('node:child_process');
const root=path.join(__dirname,'..');
const current=fs.readFileSync(path.join(root,'deployment/staging_connector/ok-recovery-worker.js'),'utf8');
const previous=cp.execFileSync('git',['show','badb9ff:deployment/staging_connector/ok-recovery-worker.js'],{cwd:root,env:{...process.env,GIT_CONFIG_COUNT:'0'}}).toString();
const fixtures=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/targeted-seven-20261224/ok-tall-original-cards.json'),'utf8'));

async function capture(source,detail,options={}){
 const {image,...row}=detail;let clock=1000,changed=false,viewportHeight=927,fitted=false,restored=false,detached=false,fullCaptures=0;
 const width=Math.ceil(row.clip.x+row.clip.width+50),calls=[];
 const layout=()=>({scale:1,zoom:1,pageX:0,pageY:0,clientWidth:width,clientHeight:viewportHeight});
 const context={console,Date:{now:()=>clock},CCOwnedSourcePixels:{},
  setTimeout(fn,ms){const handle={cancel:false};setImmediate(()=>{if(!handle.cancel){clock+=ms;fn();}});return handle;},
  clearTimeout(handle){if(handle)handle.cancel=true;},
  chrome:{runtime:{onMessage:{addListener(){}}},tabs:{
   async get(){return {url:options.foreignUrl?'https://example.invalid/':row.url};},
   async sendMessage(){const result=JSON.parse(JSON.stringify(row));if(changed&&options.changed)result.status='Changed source standing';return {result};}
  },debugger:{async attach(){},async detach(){detached=true;},async sendCommand(target,method,params){
   calls.push(method);
   if(method==='Page.getLayoutMetrics')return {cssVisualViewport:layout()};
   if(method==='Runtime.evaluate')return {result:{value:{width,ratio:1}}};
   if(method==='Emulation.setDeviceMetricsOverride'){
    assert.equal(params.width,width);assert.equal(params.deviceScaleFactor,1);assert.equal(params.mobile,false);
    assert.ok(params.height>=row.clip.y+row.clip.height);viewportHeight=params.height;fitted=true;return {};
   }
   if(method==='Emulation.clearDeviceMetricsOverride'){viewportHeight=927;restored=true;return {};}
   if(method==='Page.captureScreenshot'){fullCaptures++;return new Promise(()=>{});}
   throw Error('Unexpected source command '+method);
  }}}
 };
 vm.createContext(context);vm.runInContext(source,context);
 // Replay an unchanged original card at the native-frame output boundary.
 // Pixel geometry/Chrome failure controls are explicit simulations, not new organizations.
 context.visibleOklahomaCard=async(_id,clip)=>{
  if(clip.y+clip.height>viewportHeight)return null;
  changed=true;return image;
 };
 let result,error;try{result=await context.captureOklahomaDetail(42,row,true);}catch(e){error=e.message;}
 return {result,error,fitted,restored,detached,fullCaptures,calls,elapsed:clock-1000};
}

test('three independently captured long cards reproduce the prior screenshot timeout and retain original bytes after fitting',async()=>{
 assert.equal(new Set(fixtures.map(c=>c.organization.ein)).size,3);
 for(const item of fixtures){
  const before=await capture(previous,item.detail);assert.equal(before.result.result.capture_error,'screenshot_timeout');assert.equal(before.fullCaptures,1);
  const after=await capture(current,item.detail);
  assert.equal(after.result.result.image,item.detail.image);assert.deepEqual(after.result.result.rows,item.detail.rows);
  assert.equal(after.fitted,true);assert.equal(after.restored,true);assert.equal(after.detached,true);assert.equal(after.fullCaptures,0);
  assert.ok(after.elapsed<=6000);
 }
});
test('source navigation and changed-field controls cannot publish a fitted image',async()=>{
 const record=fixtures[0].detail;
 const foreign=await capture(current,record,{foreignUrl:true});assert.match(foreign.error,/navigated away/);assert.equal(foreign.fitted,false);
 const changed=await capture(current,record,{changed:true});assert.match(changed.error,/fields changed/);assert.equal(changed.result,undefined);assert.equal(changed.restored,true);assert.equal(changed.detached,true);
});

module.exports={capture,current};
