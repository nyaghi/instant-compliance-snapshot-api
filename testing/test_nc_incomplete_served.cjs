const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto;
const source=fs.readFileSync(process.argv[2],'utf8'),cases=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
const origin='https://charityclarity-final-four-29-2.onrender.com',reason='NY_CONNECTOR_REGISTRY_NC_RESULT_COUNT_MISMATCH';
const caps=[...JSON.parse(source.match(/response\?\.ok && (\[[^\]]+\])/)[1]),'il-ga-public-dom-v1','il-ga-complete-search-v2',
 'il-session-reuse-v1','il-large-pages-v1','final-four-public-v1','nc-selected-history-v1','il-dom-events-v1'];
async function check(item){let listener,query={state:'NC',operation:'search',name:item.name},starts=0,searches=0,observed;
 const part={schema:1,state:'NC',query,complete:false,verification_pending:false,displayed_total:2,
  rows:[1,2,3].map(n=>({'CSL Legal Name':item.name,'CSL Type':'In-Process',Status:'In-Process',License:'','Expiration Date':'',
   profile_url:'https://www.sosnc.gov/online_services/search/charities_profile/'+(90000000+n)})),
  source_url:'https://www.sosnc.gov/online_services/search/Charities_Results'};
 const window={addEventListener:(t,f)=>{if(t==='message')listener=f;},postMessage:m=>{
  let r={ok:true,cleanup_complete:true};if(m.action==='ping')r={ok:true,version:'0.6.135',capabilities:caps};
  if(m.action==='search'){searches++;r={ok:false,reason,nc_partial_candidates:part};}
  queueMicrotask(()=>listener({source:window,origin,data:{...m,...r,direction:'response',
    il_transport:{protocol:'il-bound-replies-v1',extension_id:'a'.repeat(32),lookup_id:m.lookup_id||null}}}));
 }};
 const ctx={window,location:{origin,pathname:'/',search:''},document:{visibilityState:'visible',querySelector:()=>null,getElementById:()=>null},
  crypto,URLSearchParams,AbortSignal,Date,setTimeout,clearTimeout,fetch:async(url,options)=>{
   assert.ok(url.startsWith(origin+'/'));const p=JSON.parse(options.body);let out={};
   if(p.action==='start'){starts++;out={phase:'search',query,query_id:'bound-query',check_token:'signed-fixture',lookup_remaining_ms:300000};}
   else if(p.action==='fail'){observed=p;assert.deepEqual(p.nc_partial_candidates,part);
    assert.equal(p.query_id,'bound-query');assert.equal(p.reason,reason);
    out={phase:'complete',result:{state:'NC',ein:item.ein,status:'Unable to Confirm',success:false,
      identity_review:{candidates:part.rows.map((r,i)=>({id:String(i),name:r['CSL Legal Name'],identifier:'NCAPP-'+(90000001+i)}))}}};}
   return {ok:true,status:200,json:async()=>out};}};
 vm.runInNewContext(source,ctx);
 const result=await window.CCNYConnector.lookup({state:'NC',organization_name:item.name,ein:item.ein,
  email:'fixture@example.invalid',admin_passcode:'not-a-credential',device_id:'fixture-device'});
 assert.equal(starts,1);assert.equal(searches,1);assert.equal(observed.nc_partial_candidates.complete,false);
 assert.equal(result.identity_review.candidates.length,3);assert.equal(result.success,false);
 return {ein:item.ein,name:item.name,query_bound_partial_candidates:3,source_searches:1,live_searches:0};
}
(async()=>{assert.equal(cases.length,500);assert.equal(new Set(cases.map(c=>c.ein)).size,500);
 const rows=[];for(const item of cases)rows.push(await check(item));
 if(process.argv[4])fs.writeFileSync(process.argv[4],JSON.stringify({passed:true,distinct_organizations:500,live_searches:0,rows},null,2));
 console.log('500 distinct organizations: actual served browser-to-server incomplete-candidate handoff passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
