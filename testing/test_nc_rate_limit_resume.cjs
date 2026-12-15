const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const input=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
assert.equal(input.length,500);assert.equal(new Set(input.map(r=>r.ein)).size,500);
const source=fs.readFileSync(path.join(root,'deployment/nc-rate-limit-recovery.js'),'utf8');
const identity={};vm.runInNewContext(fs.readFileSync(path.join(root,'web-staging/identity-review.js'),'utf8'),{window:identity});
const create=vm.runInNewContext(fs.readFileSync(path.join(root,'deployment/post-run-recovery.js'),'utf8')+'\ncreatePostRunRecovery',
 {AbortController,performance,setTimeout,clearTimeout});
function harness(row){let calls=0,manual=0;const runner=create({lookup:async()=>{calls++;return row;},contains:r=>r===row,
 commit:()=>assert.fail('An exhausted source failure cannot become a conclusive status'),display:()=>{},rowBusy:()=>{},observe:()=>{},
 statusLabel:identity.CCIdentityReview.statusLabel,historyOnly:identity.CCIdentityReview.usesSearchHistoryOnly});
 return {runner,calls:()=>calls,manual:()=>manual,runManual:()=>runner.retryRow(row,async()=>{manual++;return row;})};}
const reason='NY_CONNECTOR_NC_RATE_LIMITED';
async function main(){let rows=[];
 for(const item of input){let done,timers=0,cleared=0,notices=[];
  const wait=vm.runInNewContext(source+'\nwaitNcRateLimitRecovery',{Date,setTimeout:(f,ms)=>{assert.equal(ms,30000);timers++;done=f;return 1;},clearTimeout:()=>cleared++});
  const state={recovery:{action:'fresh_browser',attempt:1,reason,pause_ms:30000}};
  let advanced=false;const controller=new AbortController();
  const pending=wait(state,'NC',controller.signal,Date.now()+90000,s=>notices.push(s)).then(()=>advanced=true);
  assert.equal(timers,1);assert.equal(advanced,false);done();await pending;assert.equal(advanced,true);
  assert.match(notices[0],/automatically resuming/);
  const aborted=new AbortController();const cancelled=wait(state,'NC',aborted.signal,Date.now()+90000);
  const error=new Error('new run starting');aborted.abort(error);await assert.rejects(cancelled,e=>e===error);assert.equal(cleared,1);
  const before=timers;await wait(state,'MI',undefined,Date.now()+90000);assert.equal(timers,before);
  await assert.rejects(wait(state,'NC',undefined,Date.now()+1000),/allowance/);
  await assert.rejects(wait({recovery:{...state.recovery,pause_ms:0}},'NC',undefined,Date.now()+90000),/allowance/);
  const exhausted={state:'NC',organization_name:item.name,ein:item.ein,status:'Site Not Reachable',success:false,
    source_availability:{schema:1,kind:'rate_limited',signal:reason},
    nc_automatic_recovery:{schema:1,reason,attempts:1,exhausted:true}};
  const h=harness(exhausted);await h.runner.start([exhausted],{});assert.equal(h.calls(),0);
  await h.runManual();assert.equal(h.manual(),1);
  // A first failure still has ordinary automatic recovery; exhaustion is required.
  for(const change of [{nc_automatic_recovery:undefined},{nc_automatic_recovery:{...exhausted.nc_automatic_recovery,exhausted:false}},
    {source_availability:{schema:2,signal:reason}},{state:'MI'}]){
    const row={...exhausted,...change},control=harness(row);await control.runner.start([row],{});assert.equal(control.calls(),1);
  }
  rows.push({ein:item.ein,name:item.name,automatic_pause_checked:true,cancellation_checked:true,
    repeated_source_failure_remains_unconfirmed:true,first_failure_still_automatic:true,live_searches:0});
 }
 const proof={passed:true,state:'NC',distinct_organizations:500,live_searches:0,rows};
 if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify(proof,null,2));
 console.log('500 distinct organizations: automatic pause/resume, cancellation, deadline, first-failure recovery and exhausted-recovery guards passed.');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
