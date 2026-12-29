// Source-bound actual interpreted rows; API/browser response clocks modeled.
const fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process'),assert=require('node:assert/strict');
const cases=JSON.parse(fs.readFileSync('testing/fixtures/dc-inspection-cache-20261229/cases.json','utf8'));
const prior=cp.execFileSync('git',['show','3334d9d05244d8f61b7081850c2fc70905011ab7:deployment/dc-boss-ui.js'],{encoding:'utf8'}),candidate=fs.readFileSync('deployment/dc-boss-ui.js','utf8');
async function replay(source,c,{legacy=false,changed=false}={}){
 let now=(c.request.issued_at+1)*1000,receive,captures=0,archives=0;
 // Bind retained master interpretation to its own captured request envelope.
 const row={state:'DC',ein:c.ein,organization_name:c.request.name,dc_discovery_source:'dc-boss-discovery-v1',...c.verified_result};delete row.evidence_url;
 const identifier=row.matched_registry_identifier;assert(identifier&&row.status&&row.dc_discovery_source==='dc-boss-discovery-v1');
 const d={...c.request,operation:'detail',identifier,inspection_snapshot_schema:1,archive_expires_at:c.request.issued_at+120};if(legacy){delete d.inspection_snapshot_schema;delete d.archive_expires_at;}
 const origin='https://charityclarity-final-four-29-2.onrender.com';
 const window={addEventListener:(_,fn)=>receive=fn,removeEventListener(){},postMessage(m){if(m.direction!=='request')return;if(m.request.operation==='detail')captures++;queueMicrotask(()=>receive({source:window,origin,data:{channel:m.channel,direction:'response',id:m.id,result:{ok:true,request:m.request,image:'source-transport-seam'}}}));}};
 const context={window,location:{origin},crypto:{randomUUID:()=> 'local-ui-transport'},Date:{now:()=>now},setTimeout:()=>1,clearTimeout(){},AbortSignal,DOMException,
  fetch:async(_,request)=>{const p=JSON.parse(request.body);let data;
   if(p.action==='dc-boss-start')data={request:c.request,token:'local-start'};
   else if(p.action==='dc-boss-search')data={phase:'inspect',request:c.request,token:'local-inspect'};
   else if(p.action==='dc-boss-finish'){now=(c.request.issued_at+(legacy?85:92))*1000;data={phase:'capture',result:row,requests:[d],token:'local-archive'};}
   else if(p.action==='dc-boss-capture'){archives++;data={result:{...row,evidence_url:c.verified_result.evidence_url||'/state-snapshots/source-bound-test.pdf',...(changed?{matched_registry_identifier:'000000'}:{})}};}
   else throw Error('Unexpected API stage');
   return{ok:true,json:async()=>structuredClone(data)};
  }};
 vm.createContext(context);vm.runInContext(source,context);
 const result=await context.dcBossLookup({apiBase:origin,credentials:{},name:c.request.name,ein:c.ein,aliases:[]});
 assert.equal(result.status,row.status);assert.equal(result.matched_registry_identifier,identifier);return{captures,archives,result};
}
(async()=>{for(const c of cases){
 const before=await replay(prior,c),after=await replay(candidate,c),legacy=await replay(candidate,c,{legacy:true}),changed=await replay(candidate,c,{changed:true});
 assert.equal(before.captures,0);assert(!before.result.evidence_url);
 assert.equal(after.captures,1);assert.equal(after.archives,1);assert(after.result.evidence_url);
 assert.equal(legacy.captures,0);assert(!legacy.result.evidence_url);
 assert(!changed.result.evidence_url,'Changed archived identity must not replace the master result');
}console.log(JSON.stringify({distinctSourceOrganizations:cases.length,priorMissingSnapshotReproduced:true,lateCacheAcknowledged:true,legacyDeadlinePreserved:true,changedIdentityRejected:true,mode:'Offline controlled UI transport, not fresh live product checks'}));})().catch(e=>{console.error(e);process.exitCode=1;});
