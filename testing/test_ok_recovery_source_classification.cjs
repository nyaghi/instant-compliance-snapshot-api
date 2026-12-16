const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const input=JSON.parse(fs.readFileSync(process.env.CC_OK_YX_MODELS500,'utf8'));
const source=fs.readFileSync('deployment/post-run-recovery.js','utf8').replace(/\r\n/g,'\n');
const before=cp.execFileSync('git',['show','20edc27:deployment/post-run-recovery.js'],{encoding:'utf8'}).replace(/\r\n/g,'\n');
const win={};vm.runInNewContext(fs.readFileSync('web-staging/identity-review.js','utf8'),{window:win});
vm.runInNewContext(fs.readFileSync('web-staging/excel-export.js','utf8'),{window:win,Blob,TextEncoder,URL,location:{origin:'https://local.fixture'}});
const load=code=>vm.runInNewContext(code+'\ncreatePostRunRecovery',{AbortController,performance,setTimeout,clearTimeout});
const old=load(before),fixed=load(source),fixture=JSON.parse(fs.readFileSync('testing/fixtures/ok-recovery-source-20261216.json','utf8'));
function harness(create,first,next,options={}){
 const state={row:first,calls:0,events:[],present:true};
 state.runner=create({lookup:async()=>{state.calls++;if(options.remove)state.present=false;if(options.cancel)state.runner.stop('new run');return next;},
  contains:row=>state.present&&state.row===row,commit:(_,row)=>{state.row=row;},observe:e=>state.events.push(e),display(){},rowBusy(){},
  statusLabel:win.CCIdentityReview.statusLabel,historyOnly:win.CCIdentityReview.usesSearchHistoryOnly});
 return state;
}
const proof=[],exportRows=[];let completedChecks=0;
test('recorded failure is two source-unavailable attempts, not a verified registration',()=>{
 assert.equal(fixture.final_export_status,'Review required');assert.equal(fixture.audit.attempts.length,2);
 assert.ok(fixture.audit.attempts.every(a=>a.status==='Site Not Reachable'&&a.reason==='OK_SEARCH_INCOMPLETE'));
 assert.equal(fixture.audit.first_status,'Unable to Confirm');assert.match(fixture.audit.first_comments,/not submitted/);
 completedChecks++;
});
test('500 distinct real organizations: retain final source classification and fresh incomplete history, preserve two retries',async()=>{
 assert.equal(input.distinct_organizations,500);assert.equal(new Set(input.rows.map(x=>x.organization.ein)).size,500);
 for(const row of input.rows){
  const first={...row.first,_request_id:'original',reviewed_alternate_names:['reviewed original']},next=row.latest;
  const control=harness(old,first,next);await control.runner.start([first],{});
  assert.equal(control.row,first);assert.equal(control.calls,2);assert.equal(win.CCIdentityReview.statusLabel(control.row),'Review required');
  const candidate=harness(fixed,first,next);await candidate.runner.start([first],{});
  assert.equal(candidate.calls,2);assert.equal(candidate.row.status,'Site Not Reachable');assert.equal(win.CCIdentityReview.statusLabel(candidate.row),'Site Not Reachable');
  assert.equal(candidate.row.search_history_url,next.search_history_url);assert.equal(candidate.row.source_availability,next.source_availability);
  assert.equal(candidate.row._request_id,'original');assert.equal(candidate.row.reviewed_alternate_names,first.reviewed_alternate_names);
  assert.equal(candidate.row.matched_registry_identifier,undefined);assert.equal(candidate.events[0].outcome,'source_unavailable');
  assert.equal(candidate.events[0].first_status,'Unable to Confirm');assert.equal(candidate.events[0].attempts.length,2);
  exportRows.push(candidate.row);
  proof.push({name:row.organization.name,ein:row.organization.ein,source_unavailable:true,fresh_history:true,original_attempt_preserved:true,no_extra_retries:true});
 }
 completedChecks++;
});
test('500 recovered source-failure rows retain Site Not Reachable in both workbook sheets',async()=>{
 const bytes=Buffer.from(await win.CCExcelExport.build(exportRows).arrayBuffer()).toString('utf8');
 assert.equal(exportRows.length,500);assert.equal((bytes.match(/>Site Not Reachable</g)||[]).length,1000);
 completedChecks++;
});
test('500 organizations: identity, state, source contract, history, cancellation and result guards stay closed',async()=>{
 for(const row of input.rows){
  const first={...row.first,_request_id:'first'};
  const cases=[{ein:'000000000'},{state:'NC'},{success:true},{source_availability:{}},
   {source_availability:{...row.latest.source_availability,terminal:true}},
   {source_availability:{...row.latest.source_availability,signal:'other'}},
   {source_availability:{...row.latest.source_availability,schema:2}},
   {reason_code:'OK_FILING_IDENTITY_REVIEW'},{matched_registry_identifier:'123'},{matched_registry_name:'Confirmed'},
   {evidence_url:'/state-snapshots/'+'a'.repeat(64)+'.pdf'},
   {confirmation_required:true},{identity_review:{candidates:[{identifier:'123'}]}},
   {comments:''},{search_history_url:''},{evidence_bundle_url:'/foreign.zip'}];
  for(const change of cases){
   const next={...row.latest,...change},control=harness(old,first,next),h=harness(fixed,first,next);
   await control.runner.start([first],{});await h.runner.start([first],{});
   // Existing filing-review handoffs are intentionally retained by the baseline.
   assert.equal(JSON.stringify(h.row),JSON.stringify(control.row),JSON.stringify(change));
   assert.equal(h.calls,control.calls);assert.equal(h.events[0]?.outcome,control.events[0]?.outcome);
  }
  for(const option of [{remove:true},{cancel:true}]){const h=harness(fixed,first,row.latest,option);await h.runner.start([first],{});assert.equal(h.row,first);}
  const alreadyUnavailable={...first,status:'Site Not Reachable'},untouched=harness(fixed,alreadyUnavailable,row.latest);
  await untouched.runner.start([alreadyUnavailable],{});assert.equal(untouched.row,alreadyUnavailable);assert.equal(untouched.events[0].outcome,'unresolved');
  for(const change of [{confirmation_required:true},{identity_review:{candidates:[{}]}},
    {status:'Current',success:true,evidence_url:'/state-snapshots/'+'a'.repeat(64)+'.pdf'}]){
   const protectedFirst={...first,...change},h=harness(fixed,protectedFirst,row.latest);await h.runner.start([protectedFirst],{});assert.equal(h.calls,0);
  }
 }
 completedChecks++;
});
test('only the narrow result-retention branch changes; all searches, limits, collectors and matching unchanged',()=>{
 const start=source.indexOf("        } else if (kind === 'status' && row.state === 'OK' && row.reason_code === 'OK_SEARCH_INCOMPLETE'");
 const end=source.indexOf("        } else if (kind === 'status' && (row.state === 'NV'",start);
 assert.ok(start>0&&end>start);assert.equal(source.slice(0,start)+source.slice(end),before);
 for(const name of ['registry_snapshot_server.py','deployment/ok_first_pass.py','deployment/ok-first-pass-ui.js',
 'deployment/staging_connector/ok-first-pass-worker.js','deployment/staging_connector/owned-source-pixels.js',
 'deployment/staging_connector/state-snapshot-worker.js','deployment/search_history.py','web-staging/identity-review.js','web-staging/optimized-workflows.js']){
  const oldFile=cp.execFileSync('git',['show','20edc27:'+name],{encoding:'utf8',maxBuffer:10000000}).replace(/\r\n/g,'\n');
  assert.equal(fs.readFileSync(name,'utf8').replace(/\r\n/g,'\n'),oldFile,name);
 }
 completedChecks++;
});
test.after(()=>{if(process.env.CC_OK_YX_PROOF500)fs.writeFileSync(process.env.CC_OK_YX_PROOF500,JSON.stringify({passed:proof.length===500&&completedChecks===5,state:'OK',distinct_organizations:proof.length,live_searches:0,controlled_adverse_cases:500*22,workbook_status_cells:1000,existing_attempts_per_row:2,rows:proof},null,2));});
