// Private archived API outputs + their own original native PDFs. This tests
// only recovery adoption, not acquisition/parsing or full-path qualification.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const file=process.argv[2];assert.ok(file,'Pass the private, provenance-bound controller cohort');
const input=JSON.parse(fs.readFileSync(file,'utf8'));
assert.equal(input.selected_distinct_organizations,100);assert.equal(input.cases.length,100);
const root=path.resolve(__dirname,'..');
const code=fs.readFileSync(process.env.CC_RECOVERY_SOURCE||path.join(root,'deployment/post-run-recovery.js'),'utf8');
const create=vm.runInNewContext(code+'\ncreatePostRunRecovery',{AbortController,performance,setTimeout,clearTimeout});
(async()=>{
 const seen=new Set(),results=[];
 for(const c of input.cases){
  const next=c.row,ein=next.ein.replace(/\D/g,'');assert.ok(!seen.has(ein));seen.add(ein);
  for(const [file,expected] of [[c.api,c.api_sha256],[c.native_original,c.native_sha256]])
   assert.equal(crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),expected,'Original evidence integrity changed');
  const first={state:'GA',ein:next.ein,organization_name:next.organization_name,status:'Unable to Confirm',success:false,
   reason_code:'PORTAL_ERROR',_request_id:'simulated-failure-'+ein,reviewed_alternate_names:next.reviewed_alternate_names};
  let actual=first,calls=0;const events=[];
  const runner=create({lookup:async()=>{calls++;return next;},contains:r=>r===actual,commit:(_old,fresh)=>{actual=fresh;},
   statusLabel:r=>r.status,historyOnly:()=>false,rowBusy:()=>{},display:()=>{},observe:e=>events.push(e)});
  await runner.start([first],{});
  assert.equal(calls,1);assert.equal(actual.status,next.status,ein+' actual archived Georgia result must survive recovery');
  assert.equal(actual.identity_review,next.identity_review,'Retain all fresh candidate/source/signature-placeholder fields together');
  assert.equal(actual._request_id,first._request_id);assert.equal(events[0].outcome,'identity_review');
  assert.ok(actual.identity_review.candidates.every(c=>!c.decision));
  for(const field of ['ein','organization_name','state','matched_registry_name','matched_registry_identifier','computed_due_date','evidence_url'])
   assert.equal(actual[field],next[field]);
  results.push({ein,name:next.organization_name,status:actual.status,candidates:actual.identity_review.candidates.length,passed:true});
 }
 console.log(JSON.stringify({passed_archived_controller_organizations:seen.size,signature_placeholders:true,initial_failures_simulated:true,
  source_acquisition_parser_replayed:false,qualified_full_path_organizations:0,full_local_gate_passed:false,results},null,2));
})().catch(error=>{console.error(error);process.exitCode=1;});
