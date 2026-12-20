/* Actual worker readiness polling over native observations of unchanged captures.
 * Time follows the original observed interval. Browser ownership is doubled.
 */
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const assert=require('node:assert/strict'),{createHash}=require('node:crypto');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const worker=fs.readFileSync(path.join(__dirname,'../deployment/staging_connector/registry-worker.js'),'utf8');
const begin=worker.indexOf('async function registryReady('),end=worker.indexOf('async function registryNorthCarolinaVisibility(',begin);
assert(begin>0&&end>begin);
let elapsed=0,polls=0,visibility=0;const trace=[];
class ReplayDate extends Date{static now(){return input.start_ms+elapsed;}}
const job={registryState:'NC',tab:1,closed:false,activeExpiresAt:input.start_ms+60000};
const ctx={Date:ReplayDate,JSON,Error,URL,Math,Array,P:{TRIAL_ORIGIN:true},owned:new Set([1]),
 wfAwait:async(_,__,fn)=>fn(),wfReturn:(_,__,value)=>value,diagnostic:()=>{},
 registryNevadaVisibleSnapshot:async()=>null,
 registryReadinessMessage:async()=>{polls++;const value=elapsed<input.interval_ms?input.first:input.after;
  if(!trace.length||trace.at(-1).ready!==value.ready)trace.push({elapsed_ms:elapsed,ready:value.ready,verification_pending:value.verification_pending});return value;},
 registryNorthCarolinaVisibility:async()=>{visibility++;return null;},
 nap:async ms=>{elapsed+=ms;},registryOrigin:()=> 'https://www.sosnc.gov',
 chrome:{tabs:{get:async()=>({url:input.first.url,title:'Just a moment...'})}}
};
vm.createContext(ctx);vm.runInContext(worker.slice(begin,end)+';this.run=registryReady;',ctx);
(async()=>{let result,error;try{result=await ctx.run(job,'offline-prior-form','/online_services/search/Charities_Results',45000,input.query);}catch(e){error=e.message;}
 process.stdout.write(JSON.stringify({result,error,elapsed_ms:elapsed,polls,visibility_attempts:visibility,trace,
 worker_source_sha256:createHash('sha256').update(worker).digest('hex'),
 boundary:'Offline actual worker; native original-document readiness observations; virtual original interval; browser ownership doubled. No challenge action or network.'}));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
