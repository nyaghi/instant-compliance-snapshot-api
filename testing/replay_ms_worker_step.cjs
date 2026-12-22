// Real MS worker branch; local Chrome/navigation doubles, original reader results.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const source=fs.readFileSync(path.join(__dirname,'../deployment/staging_connector/registry-worker.js'),'utf8');
let now=input.now_ms;
class Clock extends Date{static now(){return now;}}
const form='https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx';
const job=input.job||{registryState:'MS',tab:null,closed:false,generation:1,activeExpiresAt:now+input.remaining_ms,
 sender:{url:'https://charityclarity-final-four-29-2.onrender.com/'}};
job.pending=input.command_id;const q=input.query,trace=[];
if(Array.isArray(job.msPartialRetriedNames))job.msPartialRetriedNames=new Set(job.msPartialRetriedNames);
const ctx={URL,Date:Clock,Set,Map,Promise,P:{TRIAL_ORIGIN:true,validQuery:()=>true,registryAllowed:()=>true},
 owned:new Set([1]),isActive:()=>!job.closed,diagnostic:(type,_,detail)=>trace.push({type,detail}),
 wfAwait:(_,__,fn)=>fn(),wfReturn:(_,__,v)=>v,
 chrome:{tabs:{get:async()=>({url:form})}},nap:async ms=>{now+=ms;},
 registryReady:async()=>({ready:true}),registryNavigate:async j=>{j.tab=1;return {ready:true};},
 registryMessage:async(_,message)=>{assert.deepEqual(message.query,q);trace.push({action:message.action,query:message.query});return input.source;}};
const doubles={registryNavigate:ctx.registryNavigate,registryReady:ctx.registryReady,registryMessage:ctx.registryMessage};
vm.createContext(ctx);vm.runInContext(source,ctx);Object.assign(ctx,doubles);
const protocol=fs.readFileSync(path.join(__dirname,'../deployment/staging_connector/protocol.js'),'utf8');
const a=protocol.indexOf('  function validQuery('),b=protocol.indexOf('  function sameQuery(',a);
ctx.TRIAL_ORIGIN='https://charityclarity-final-four-29-2.onrender.com';
vm.runInContext(protocol.slice(a,b)+';this.checkQuery=validQuery;',ctx);ctx.P.validQuery=ctx.checkQuery;
(async()=>{let result,error;try{result=await ctx.performRegistryQueryInner(job,q);}catch(e){error=e.message;}
 if(job.msPartialRetriedNames)job.msPartialRetriedNames=[...job.msPartialRetriedNames];
 process.stdout.write(JSON.stringify({result,error,job,trace,worker_source_sha256:createHash('sha256').update(source).digest('hex'),
  boundary:'Offline MS worker: original reader result; Chrome ownership/navigation doubled; no live source work.'}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
