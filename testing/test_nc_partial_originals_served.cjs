const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto;
const source=fs.readFileSync(process.argv[2],'utf8'),cases=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
const origin='https://charityclarity-final-four-29-2.onrender.com',reason='NY_CONNECTOR_REGISTRY_NC_RESULT_COUNT_MISMATCH';
const caps=[...JSON.parse(source.match(/response\?\.ok && (\[[^\]]+\])/)[1]),'il-ga-public-dom-v1','il-ga-complete-search-v2',
 'il-session-reuse-v1','il-large-pages-v1','final-four-public-v1','nc-selected-history-v1','il-dom-events-v1','nc-partial-originals-v1'];
async function check(item,timeout=false,cancel=false){let listener,query={state:'NC',operation:'search',name:item.name},starts=0,searches=0,details=0,failures=0,advances=0,finished=0;
 const control=new AbortController(),deadline=Date.now()+30000;
 const part={schema:1,state:'NC',query,complete:false,verification_pending:false,displayed_total:2,
  rows:[1,2,3].map(n=>({'CSL Legal Name':item.name,'CSL Type':'In-Process',Status:'In-Process',License:'','Expiration Date':'',
   profile_url:'https://www.sosnc.gov/online_services/search/charities_profile/'+(90000000+n)})),
  source_url:'https://www.sosnc.gov/online_services/search/Charities_Results'};
 const plan=n=>({phase:'search',query:{state:'NC',operation:'detail',identifier:'NCAPP-'+(90000000+n),url:part.rows[n-1].profile_url,history:'profile'},
  query_id:'detail-'+n,check_token:'signed-fixture',lookup_remaining_ms:300000,nc_partial_originals:{schema:1,deadline:timeout?Date.now()/1000:deadline/1000}});
 const done={phase:'complete',result:{state:'NC',ein:item.ein,status:'Unable to Confirm',success:false,identity_review:{search_complete:false,candidates:part.rows.map((r,i)=>({identifier:'NCAPP-'+(90000001+i)}))}}};
 const window={addEventListener:(t,f)=>{if(t==='message')listener=f;},postMessage:m=>{
  let r={ok:true,cleanup_complete:true};if(m.action==='ping')r={ok:true,version:'0.6.135',capabilities:caps};
  if(m.action==='search'){if(m.query.operation==='search'){searches++;r={ok:false,reason,nc_partial_candidates:part};}
   else{details++;assert.equal(m.query.history,'profile');if(cancel){queueMicrotask(()=>control.abort());return;}if(timeout)return;r={ok:true,evidence:{query:m.query,complete:true,fields:{}}};}}
  if(m.action==='finish')finished++;
  queueMicrotask(()=>listener({source:window,origin,data:{...m,...r,direction:'response',
    il_transport:{protocol:'il-bound-replies-v1',extension_id:'a'.repeat(32),lookup_id:m.lookup_id||null}}}));
 }};
 const ctx={window,location:{origin,pathname:'/',search:''},document:{visibilityState:'visible',querySelector:()=>null,getElementById:()=>null},
  crypto,URLSearchParams,AbortSignal,AbortController,Date,setTimeout,clearTimeout,fetch:async(url,options)=>{
   assert.ok(url.startsWith(origin+'/'));const p=JSON.parse(options.body);let out={};
   if(p.action==='start'){starts++;assert.equal(p.nc_partial_originals_protocol,'nc-partial-originals-v1');out={phase:'search',query,query_id:'bound-query',check_token:'signed-fixture',lookup_remaining_ms:300000};}
   else if(p.action==='fail'){failures++;if(failures===1){assert.deepEqual(p.nc_partial_candidates,part);assert.equal(p.query_id,'bound-query');out=plan(1);}
    else{assert(timeout);assert.equal(p.query_id,'detail-1');out=done;}}
   else if(p.action==='advance'){advances++;assert.equal(p.query_id,'detail-'+advances);out=advances<3?plan(advances+1):done;}
   return {ok:true,status:200,json:async()=>out};}};
 vm.runInNewContext(source,ctx);
 try{const result=await window.CCNYConnector.lookup({state:'NC',organization_name:item.name,ein:item.ein,
  email:'fixture@example.invalid',admin_passcode:'not-a-credential',device_id:'fixture-device',signal:control.signal});
  assert(!cancel);assert.equal(result.identity_review.search_complete,false);assert.equal(result.success,false);
 }catch(e){assert(cancel&&control.signal.aborted,e.stack);}
 assert.equal(starts,1);assert.equal(searches,1);assert.equal(details,timeout||cancel?1:3);assert.equal(advances,timeout||cancel?0:3);assert(finished>=1);
}
(async()=>{assert.equal(cases.length,500);assert.equal(new Set(cases.map(c=>c.ein)).size,500);for(const item of cases)await check(item);
 await check(cases[0],true);await check(cases[0],false,true);
 console.log('500 distinct NC inputs: actual served command continuation, optional timeout, and caller cancellation passed; no live searches.');
})().catch(e=>{console.error(e);process.exitCode=1;});
