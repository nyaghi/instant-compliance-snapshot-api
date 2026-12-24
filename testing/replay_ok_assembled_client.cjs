// Local transport replay. Every row comes from the actual source-to-master replay.
// Replace only the native actor's transport boundary; execute the assembled run,
// recovery policy, first-result storage and final result map without rewriting them.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
(async()=>{
 const input=JSON.parse(fs.readFileSync(0,'utf8')),window={},events=[],published=[];
 const context={window,document:{documentElement:{dataset:{ccOkFirstPass:'1'}}},location:{origin:'https://charityclarity-final-four-29-2.onrender.com',search:''},
  crypto:{randomUUID:()=> 'local-source-workflow-replay'},URL,URLSearchParams,AbortController,AbortSignal,performance,setTimeout,clearTimeout,
  fetch:()=>{throw Error('No network is allowed in local assembled-client replay');}};
 vm.createContext(context);
 vm.runInContext(fs.readFileSync('web-staging/identity-review.js','utf8'),context);
 vm.runInContext(fs.readFileSync('deployment/post-run-recovery.js','utf8'),context);
 let calls=0;const originals=JSON.stringify(input.rows);
 window.nativeReplay=async()=>structuredClone(input.rows[Math.min(calls++,input.rows.length-1)]);
 let source=fs.readFileSync(input.assembled,'utf8');
 const marker='  window.CCOptimized=Object.freeze({';
 assert.equal(source.split(marker).length,2);
 source=source.replace(marker,'  oklahomaLookup=window.nativeReplay;\n'+marker);
 vm.runInContext(source,context);
 const rows=await window.CCOptimized.run({apiBase:context.location.origin,name:input.organization.name,ein:input.organization.ein,
  states:['OK'],aliases:[],mode:'standard',credentials:{},signal:new AbortController().signal,
  onResult:r=>published.push(r),onRecovery:message=>events.push(message),externalLookup:()=>{throw Error('Wrong source route');}});
 assert.equal(rows.length,1);assert.equal(rows[0].ein,input.organization.ein);
 assert.equal(published.length,1,'Main progress must not count the retry twice');
 let result=rows[0];
 const recovery=context.createPostRunRecovery({lookup:window.nativeReplay,contains:r=>r===result,commit:(_,r)=>{result=r;},
  display(){},rowBusy(){},statusLabel:window.CCIdentityReview.statusLabel,historyOnly:window.CCIdentityReview.usesSearchHistoryOnly,observe(){}});
 const beforePostRun=calls;await recovery.start([result],{});
 if(rows[0].ok_automatic_recovery)assert.equal(calls,beforePostRun,'No duplicate post-main retry batch');
 assert.equal(JSON.stringify(input.rows),originals,'Preserve the first source outcomes');
 assert.equal(window.CCIdentityReview.statusLabel(result),input.expectedLabel);
 assert(calls<=3,'Existing first attempt plus at most two retries');
 process.stdout.write(JSON.stringify({passed:true,sourceRows:input.rows.length,lookupCalls:calls,firstPublishedStatus:published[0].status,
  finalStatus:result.status,finalLabel:window.CCIdentityReview.statusLabel(result),inRunRecovery:!!rows[0].ok_automatic_recovery,
  firstOutcomePreserved:true,duplicatePostRunPrevented:!!rows[0].ok_automatic_recovery}));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
