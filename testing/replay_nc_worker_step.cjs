/* Offline source boundary: run the real NC worker on native-reader results.
 * Browser navigation/Chrome ownership are test doubles; no network is sent.
 * Record fields and original pixels come only from the supplied real captures.
 */
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {createHash}=require('node:crypto');
const root=path.join(__dirname,'..');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const worker=input.worker_revision==='base'
 ?execFileSync('git',['show','65e415f40afb4eae18d9647dfea1d4fd4b38cdde:deployment/staging_connector/registry-worker.js'],{cwd:root,encoding:'utf8'})
 :fs.readFileSync(path.join(root,'deployment/staging_connector/registry-worker.js'),'utf8');
const begin=worker.indexOf('async function registryNcSelectedHistory(');
const end=worker.indexOf('async function registryGaSearch(',begin);
assert(begin>0&&end>begin);
const protocol=fs.readFileSync(path.join(root,'deployment/staging_connector/protocol.js'),'utf8');
const validBegin=protocol.indexOf('  function validQuery('),validEnd=protocol.indexOf('  function sameQuery(',validBegin);
assert(validBegin>0&&validEnd>validBegin);
const trace=[],q=input.query;
const now=input.now_ms;
class ReplayDate extends Date{static now(){return now;}}
const job=input.job||{tab:1,registryState:'NC',closed:false,generation:1,ncProfiles:{},activeExpiresAt:now+input.remaining_ms};
job.command={id:input.command_id};job.pending=input.command_id;
let current='';
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const ctx={Date:ReplayDate,JSON,Object,Error,URL,TRIAL_ORIGIN:'https://charityclarity-final-four-29-2.onrender.com',
 P:{TRIAL_ORIGIN:true,sameQuery:same},owned:new Set([1]),
 chrome:{tabs:{get:async()=>({url:current})}},
 diagnostic:()=>{},wfAwait:async(_,__,fn)=>fn(),wfReturn:(_,__,value)=>value,
 registryStart:()=> 'https://www.sosnc.gov/online_services/search/by_title/search_charities',
 registryNavigate:async(_,url)=>{
   current=url;trace.push({operation:'navigate',url});
   if(input.profile_source_failure&&url===q.url)throw Error(input.profile_source_failure);
   return {documentId:'offline-original:'+url};
 },
 registryReady:async()=>{trace.push({operation:'ready',query:q});return {documentId:'offline-completed-original'};},
 registryMessage:async(_,message)=>{
   assert(same(message.query,q),'Worker changed the signed query');
   trace.push({operation:'message',action:message.action});
   if(message.action==='registry-nc-form')return {ok:true,phase:'submitted'};
   if(message.action==='registry-nc-rows')return input.source;
   if(message.action==='registry-nc-profile'){assert.equal(current,q.url);return input.source;}
   if(message.action==='registry-nc-filings'){
     assert.equal(current,q.url.replace('/charities_profile/','/charities_filings/'));
     return input.history||{ok:false,reason:'NY_CONNECTOR_INCOMPLETE'};
   }
   throw Error('Unrecorded source action: '+message.action);
 },
 captureStateSnapshot:async(_,query,id)=>{
   assert.equal(id,input.command_id);assert(same(query,q));
   if(input.snapshot)assert(same(input.snapshot.query,q));
   trace.push({operation:'capture',query});return input.snapshot||null;
 }};
vm.createContext(ctx);
vm.runInContext(protocol.slice(validBegin,validEnd)+';this.checkQuery=validQuery;',ctx);
vm.runInContext(worker.slice(begin,end)+';this.run=registryNorthCarolinaQuery;',ctx);
(async()=>{
 let result,snapshot=null,error;
 try{
   assert(ctx.checkQuery(q),'Actual connector protocol rejected query');
   result=await ctx.run(job,q);
   if(job.ncProfileSnapshot?.commandId===input.command_id)snapshot=job.ncProfileSnapshot.snapshot;
 }catch(e){error=e.message;}
 // Never carry old pixels into another command or cache them in the QA report.
 delete job.ncProfileSnapshot;
 process.stdout.write(JSON.stringify({result,snapshot,error,job,trace,
   worker_source_sha256:createHash('sha256').update(worker).digest('hex'),
   boundary:'Offline replay: captured source responses and original pixels; navigation and Chrome ownership doubled.'}));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
