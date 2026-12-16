const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('deployment/staging_connector/dc-boss-source.js','utf8');
const prior=require('node:child_process').execFileSync('git',['show','938f3b3:deployment/staging_connector/dc-boss-source.js'],{encoding:'utf8'});
const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_BOSS_ROSTER500,'utf8'));
const initial=Date.now(),url='https://boss.dc.gov/licensing/license-details';
function request(item,remaining=20000,legacy=false){return {state:'DC',operation:'detail',url:'https://boss.dc.gov/business/business-license-search',ein:item.ein,run_id:'a'.repeat(32),name:item.name,identifier:'400220000271',raw_status:'Active',expiration:'2028-01-31',issued_at:(initial-(legacy?10000:90000-remaining))/1000,expires_at:(initial+remaining)/1000,...(legacy?{}:{deadline_schema:1})};}
function publicFields(d){return {Licensee:d.name,'Trade Name':'N/A','License Category':'Charitable Services','License Activity':'Charitable Solicitation','License Number':d.identifier,'Premise Address':'LOCAL MODELED organization office','License Status':d.raw_status,'Issue Date':'01/23/2022','Expiration Date':'01/31/2028'};}
const text=f=>'License Information\n'+Object.entries(f).map(([k,v])=>k+'\n'+v).join('\n')+'\nLicensee Information\n';
async function replay(code,item,{remaining=20000,queue=8000,legacy=false,shotDelay=0,cancelled=false,changed=false}={}){
 let now=initial,created=0,removed=0,detached=0,released=0,shot=0,queueEnd=null,nextTimer=0;
 const timers=new Map(),d=request(item,remaining,legacy),fields=publicFields(d);
 class Clock extends Date{static now(){return now;}}
 const sandbox={module:{exports:{}},Date:Clock,URL,auroraBackgroundTrial:()=>true,
  setTimeout(fn,ms){const id=++nextTimer;timers.set(id,fn);if(ms===100)queueMicrotask(()=>{if(timers.delete(id)){now+=100;fn();}});return id;},clearTimeout:id=>timers.delete(id),
  CCSourceRail:{async acquire(sender,state,end){assert.equal(state,'DC');queueEnd=end;if(now+queue>=end-3000)throw Error('source_rail_wait_deadline');now+=queue;return {job:{}};},async release(){released++;}},
  chrome:{tabs:{async create(){created++;return {id:901};},async remove(){removed++;}},debugger:{async attach(){},async detach(){detached++;},async sendCommand(target,method,p){
   if(method==='Runtime.evaluate'){
    const args=JSON.parse(p.expression.slice(p.expression.lastIndexOf(')(')+2,-2));
    if(args.phase==='type')return {result:{value:JSON.stringify({next:'metadata'})}};
    const observed=changed&&shot?{...fields,'License Number':'999999999999'}:fields;
    return {result:{value:JSON.stringify({url,ready:'complete',text:text(observed),capture_fit:{ok:true},position:{x:0,y:0,width:1280,content:[]}})}};
   }
   if(method==='Page.getLayoutMetrics')return {cssContentSize:{width:1280,height:1600}};
   if(method==='Page.captureScreenshot'){shot++;now+=shotDelay;return {data:'TE9DQUwgTU9ERUxFRCBPSkxZIE5PVCBTVEFURSBFVklERU5DRQ=='};}
   return {};
  }}}};
 vm.runInNewContext(code,sandbox);
 const controller=new AbortController();if(cancelled)controller.abort();
 const result=await sandbox.module.exports.capture(d,{tab:{id:700,windowId:4}},controller.signal);
 assert.equal(removed,created);assert.equal(detached,created);assert.equal(released,created);
 assert.equal(timers.size,0,'Every command and cleanup timer must be cleared');
 return {result,d,fields,queueEnd,created,now,api:sandbox.module.exports};
}
test('500 actual organization inputs: queued evidence uses remaining signed time instead of requiring all30 seconds unused',async()=>{
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(r=>r.ein)).size,500);const rows=[];
 for(const item of roster){
  const old=await replay(prior,item),current=await replay(source,item);
  assert.equal(old.result.ok,false);assert.equal(old.result.reason,'source_rail_wait_deadline');assert.equal(old.created,0);
  assert.equal(current.result.ok,true,JSON.stringify(current.result));assert.equal(current.result.request,current.d);
  assert.deepEqual(JSON.parse(JSON.stringify(current.result.source_fields)),current.fields);
  assert.ok(current.result.captured_at<current.d.expires_at);assert.ok(current.result.timing.active_seconds<=30);
  assert.equal(current.queueEnd,current.d.expires_at*1000-5000);assert.equal(current.result.timing.queue_seconds,8);
  for(const [key,value] of [['Licensee','Different Organization'],['License Number','99999999'],['License Status','Revoked'],['License Activity','Not Charitable'],['Expiration Date','01/31/2027'],['Issue Date','02/30/2022']]){
   assert.equal(current.api.fields(url,text({...current.fields,[key]:value}),current.d),null,key);
  }
  rows.push({ein:item.ein,name:item.name,prior_premature_queue_failure:true,current_original_bound_capture:true,identity_and_source_field_guards_preserved:true});
 }
 if(process.env.CC_DC_CAPTURE_QUEUE_PROOF)fs.writeFileSync(process.env.CC_DC_CAPTURE_QUEUE_PROOF,JSON.stringify({passed:true,state:'DC',distinct_organizations:500,live_searches:0,controlled_queue_ms:8000,signed_remaining_ms:20000,active_limit_ms:30000,original_signed_deadline_preserved:true,rows},null,2));
});
test('500 organizations: exhausted queue, expired image, changed identity and cancellation cannot yield evidence',async()=>{
 for(const item of roster){
  for(const options of [{remaining:6000},{shotDelay:25000},{remaining:89000,shotDelay:31000},{changed:true},{cancelled:true}]){
   const r=await replay(source,item,options);assert.equal(r.result.ok,false,JSON.stringify(options));assert.equal(r.result.image,undefined);
  }
 }
});
test('500 organizations: legacy request queue and active deadlines remain identical',async()=>{
 for(const item of roster){
  const options={legacy:true,remaining:40000},a=await replay(prior,item,options),b=await replay(source,item,options);
  assert.equal(a.result.ok,true);assert.equal(b.result.ok,true);assert.equal(a.queueEnd,b.queueEnd);
  assert.equal(a.result.captured_at,b.result.captured_at);assert.equal(a.result.timing.active_seconds,b.result.timing.active_seconds);
 }
});
