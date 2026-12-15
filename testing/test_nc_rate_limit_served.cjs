// Exercise the actual generated page collector, with no browser/network access.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto;
const source=fs.readFileSync(process.argv[2],'utf8'),cases=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
const reason='NY_CONNECTOR_NC_RATE_LIMITED',origin='https://charityclarity-final-four-29-2.onrender.com';
const caps=[...JSON.parse(source.match(/response\?\.ok && (\[[^\]]+\])/)[1]),'il-ga-public-dom-v1','il-ga-complete-search-v2',
 'il-session-reuse-v1','il-large-pages-v1','final-four-public-v1','nc-selected-history-v1','il-dom-events-v1'];
async function scenario(item,persistent=false,cancel=false){
 let listener,now=1000,searches=[],actions=[],failed=0,pauseCount=0,id=0,controller=new AbortController();
 const timers=new Map(),query={state:'NC',operation:'search',name:'Documentary'};
 const window={addEventListener:(type,f)=>{if(type==='message')listener=f;},postMessage:m=>{
  actions.push(m.action);let r={ok:true,cleanup_complete:true};
  if(m.action==='ping')r={ok:true,version:'0.6.135',capabilities:caps};
  if(m.action==='search'){searches.push({at:now,query:m.query,lookup:m.lookup_id});
   r=searches.length===1||persistent?{ok:false,reason}:{ok:true,evidence:{state:'NC',query,complete:true,rows:[],total:0,search_mode:'STARTS_WITH'}};}
  queueMicrotask(()=>listener({source:window,origin,data:{...m,...r,direction:'response',
    il_transport:{protocol:'il-bound-replies-v1',extension_id:'a'.repeat(32),lookup_id:m.lookup_id||null}}}));
 }};
 const context={window,location:{origin,pathname:'/',search:''},document:{visibilityState:'visible',querySelector:()=>null,getElementById:()=>null},
  crypto,URLSearchParams,AbortSignal,Date:{now:()=>now},clearTimeout:i=>timers.delete(i),
  setTimeout:(f,ms)=>{let n=++id;timers.set(n,f);if(ms===30000){pauseCount++;queueMicrotask(()=>{if(!timers.has(n))return;
   if(cancel)controller.abort(new Error('new run starting'));else {now+=ms;timers.delete(n);f();}});}return n;},
  fetch:async(url,options)=>{assert.ok(url.startsWith(origin+'/'));const p=JSON.parse(options.body);actions.push('api:'+p.action);let res;
   if(p.action==='start')res={phase:'search',query,query_id:'failed-query',check_token:'same-signed-check',lookup_remaining_ms:300000};
   else if(p.action==='fail'&&++failed===1)res={phase:'search',query,query_id:'resumed-query',check_token:'same-signed-check-retained-evidence',
    lookup_remaining_ms:299000,recovery:{action:'fresh_browser',attempt:1,reason,pause_ms:30000}};
   else if(p.action==='advance'){assert.equal(p.query_id,'resumed-query');res={phase:'complete',result:{state:'NC',ein:item.ein,status:'Not Registered',success:true}};}
   else if(p.action==='fail')res={phase:'complete',result:{state:'NC',ein:item.ein,status:'Site Not Reachable',success:false}};
   else res={};return {ok:true,status:200,json:async()=>res};}
 };
 vm.runInNewContext(source,context);
 let result,error;try{result=await window.CCNYConnector.lookup({state:'NC',organization_name:item.name,ein:item.ein,
   email:'fixture@example.invalid',admin_passcode:'not-a-credential',device_id:'fixture-device',signal:controller.signal});}catch(e){error=e;}
 assert.equal(pauseCount,1);assert.equal(actions.filter(a=>a==='api:start').length,1);
 if(cancel){assert.match(error.message,/new run/);assert.equal(searches.length,1);assert.equal(result,undefined);}
 else {assert.ifError(error);assert.equal(searches.length,2);assert.deepEqual(searches[0].query,searches[1].query);
  assert.equal(searches[1].at-searches[0].at,30000);assert.equal(result.status,persistent?'Site Not Reachable':'Not Registered');
  assert.equal(actions.filter(a=>a==='api:advance').length,persistent?0:1);}
 assert.equal(timers.size,0);return {ein:item.ein,name:item.name,automatic_pause_ms:30000,starts:1,
  source_searches:searches.length,recovered:!persistent&&!cancel,cancelled:cancel,live_searches:0};
}
(async()=>{assert.equal(cases.length,500);assert.equal(new Set(cases.map(c=>c.ein)).size,500);let rows=[];
 for(const item of cases){rows.push(await scenario(item));await scenario(item,true);await scenario(item,false,true);}
 if(process.argv[4])fs.writeFileSync(process.argv[4],JSON.stringify({passed:true,distinct_organizations:500,
  controlled_frontend_scenarios:1500,live_searches:0,rows},null,2));
 console.log('Actual served collector: 500 distinct organizations /1500 automatic recovery, persistent failure and cancellation scenarios passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
