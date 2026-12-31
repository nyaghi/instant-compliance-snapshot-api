// Controller regression for the observed Hiking retry. Protocol input is
// reconstructed from saved UI/source fields; it is not an original API replay
// or a 100-organization state gate. The token below is deliberately synthetic.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'..');
const evidence=path.join(__dirname,'fixtures/ga-optional-retry-20261231');
const provenance=JSON.parse(fs.readFileSync(path.join(evidence,'provenance.json'),'utf8'));
assert.equal(provenance.observed_failure.outcome,'unresolved');
assert.equal(provenance.observed_failure.retry_status,'Upcoming Filing');
for(const source of provenance.sources)
  assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(evidence,source.native_image))).digest('hex'),source.native_image_sha256);
const requiredProvenance=JSON.parse(fs.readFileSync(path.join(evidence,'required-review-provenance.json'),'utf8'));
assert.equal(requiredProvenance.after.signed_UI_decisions,4);
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(evidence,requiredProvenance.source_image))).digest('hex'),requiredProvenance.source_image_sha256);
const nativeProvenance=JSON.parse(fs.readFileSync(path.join(evidence,'native-evidence-recovery-provenance.json'),'utf8'));
assert.equal(nativeProvenance.before.accept_retained_snapshot,false);
assert.equal(nativeProvenance.after.accept_retained_snapshot,true);
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(evidence,nativeProvenance.source_image))).digest('hex'),nativeProvenance.source_image_sha256);
const setProvenance=JSON.parse(fs.readFileSync(path.join(evidence,'multi-record-evidence-recovery-provenance.json'),'utf8'));
assert.deepEqual(setProvenance.after.map(c=>c.candidate_count),[1,2,3]);
assert.deepEqual(setProvenance.after.map(c=>c.signed_UI_actions),[4,8,12]);
for(const control of setProvenance.after)for(const source of control.images)
  assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(evidence,source.image))).digest('hex'),source.sha256);
const requiredNative=JSON.parse(fs.readFileSync(path.join(evidence,'required-native-evidence-provenance.json'),'utf8'));
assert.equal(requiredNative.before.automatic_evidence_retry,false);
assert.equal(requiredNative.after.actual_signed_actions,12);
assert.equal(requiredNative.after.all_candidate_PDFs_retained,true);
assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(evidence,requiredNative.source_image))).digest('hex'),requiredNative.source_image_sha256);
const controllerFile=process.env.CC_GA_CONTROLLER_FILE || path.join(root,'deployment/post-run-recovery.js');
const create=vm.runInNewContext(fs.readFileSync(controllerFile,'utf8')+'\ncreatePostRunRecovery',
  {AbortController,performance,setTimeout,clearTimeout});
const original={state:'GA',ein:'510211993',organization_name:'American Hiking Society',
  status:'Unable to Confirm',success:false,reason_code:'PORTAL_ERROR',_request_id:'preserved-first-pass',
  reviewed_alternate_names:['AMERICAN HIKING SOCIETY']};
const pdf='/state-snapshots/'+'a'.repeat(64)+'.pdf';
const recovered={...original,status:'Upcoming Filing',success:true,reason_code:'MATCH_NAME_EXACT',
  matched_registry_identifier:'CH017558',matched_registry_name:'American Hiking Society',
  computed_due_date:'2027-05-22',evidence_url:pdf,
  identity_review:{scope:'this_snapshot',token:'synthetic-controller-token',search_complete:true,exclusive:false,candidates:[
    {id:'historical',identifier:'CH000581',name:'American Hiking Society',raw_status:'Registration Terminated',expiration:'1998-10-27',decision:''},
    {id:'current',identifier:'CH017558',name:'American Hiking Society',raw_status:'Active',expiration:'2027-05-22',evidence_url:pdf,decision:''}]}};
async function exercise(next,first=original){
  const h={row:first,calls:0,events:[]};
  const runner=create({lookup:async()=>{h.calls++;return next;},contains:r=>r===h.row,
    commit:(_first,fresh)=>{h.row=fresh;},observe:e=>h.events.push(e),display:()=>{},rowBusy:()=>{},
    statusLabel:r=>r.status,historyOnly:()=>false});
  await runner.start([first],{});return h;
}
(async()=>{
  const h=await exercise(recovered);
  assert.equal(h.row.status,'Upcoming Filing','fresh Georgia result and its signed optional review must reach the user');
  assert.equal(h.row.identity_review,recovered.identity_review,'retain the complete fresh token/candidate set together');
  assert.equal(h.row._request_id,original._request_id);
  assert.equal(h.row.reviewed_alternate_names,original.reviewed_alternate_names);
  assert.ok(h.row.identity_review.candidates.every(c=>!c.decision),'recovery must never accept or reject identity');
  assert.equal(h.events[0].outcome,'identity_review');
  let controls=0;
  for(const change of [
    {ein:'000000000'},{state:'DC'},{organization_name:'Different organization'},
    {success:false},{status:'Unknown'},{evidence_url:''},{confirmation_required:true},
    {identity_review_decision:'accept'},{identity_review_evidence_final:true},
    {matched_registry_identifier:'different'},
    ...[{token:''},{scope:'other_snapshot'},{search_complete:false},{exclusive:true},
      {candidates:recovered.identity_review.candidates.map(c=>({...c,decision:'reject'}))},
      {candidates:[...recovered.identity_review.candidates,...recovered.identity_review.candidates]}]
      .map(change=>({identity_review:{...recovered.identity_review,...change}}))
  ]){
    const blocked=await exercise({...recovered,...change});
    assert.equal(blocked.row,original,'reject an unbound, unsigned, incomplete, decided or conflicting retry');controls++;
  }
  const reviewed={...original,identity_review_decision:'accept'};
  assert.equal((await exercise(recovered,reviewed)).calls,0,'never overwrite a user decision');
  // Actual screenshot-failure workflow 220 recovered a PDF but retained the
  // first token. Accept then lost that PDF. This component reconstruction uses
  // synthetic signatures; the saved full workflow exercises genuine signing.
  const optionalReady={...recovered,identity_review:{...recovered.identity_review,
    token:'synthetic-fresh-evidence-token',candidates:[recovered.identity_review.candidates[1]]}};
  const optionalMissing={...optionalReady,evidence_url:'',identity_review:{...optionalReady.identity_review,
    token:'synthetic-prior-missing-evidence-token',
    candidates:optionalReady.identity_review.candidates.map(c=>({...c,evidence_url:''}))}};
  const evidenceReady=await exercise(optionalReady,optionalMissing);
  assert.equal(evidenceReady.row.identity_review,optionalReady.identity_review,
    'evidence recovery must transfer the fresh signed review, never graft a PDF onto the old token');
  assert.equal(evidenceReady.row.evidence_url,pdf);
  assert.equal(evidenceReady.row._request_id,optionalMissing._request_id);
  const newSourceSession={...optionalReady,identity_review:{...optionalReady.identity_review,
    candidates:optionalReady.identity_review.candidates.map(c=>({...c,id:'fresh-session-id',
      source_url:'https://verify.sos.ga.gov/verification/Details.aspx?result=fresh-session'}))}};
  assert.equal((await exercise(newSourceSession,optionalMissing)).row.identity_review,newSourceSession.identity_review,
    'a new real source session has new URLs and candidate IDs; transfer its complete signed response');
  for(const change of [{state:'DC'},{ein:'000000000'},{organization_name:'Other'},
    {status:'Current'},{computed_due_date:'2099-01-01'},{registration_date:'2099-01-01'},
    {renewal_date:'2099-01-01'},{evidence_url:''},
    ...[{token:''},{scope:'other_snapshot'},{search_complete:false},{exclusive:true},
      {candidates:optionalReady.identity_review.candidates.map(c=>({...c,id:''}))},
      ...['identifier','name','ein','location','raw_status','expiration','evidence_url']
        .map(key=>({candidates:optionalReady.identity_review.candidates.map(c=>({...c,[key]:'changed'}))}))]
      .map(r=>({identity_review:{...optionalReady.identity_review,...r}}))]) {
    assert.equal((await exercise({...optionalReady,...change},optionalMissing)).row,optionalMissing);
    controls++;
  }
  // Actual native failure controls 228 exposed the same omission with the
  // two-record YWCA and three-record national/Georgia ACLU sets. These are
  // observed source facts with synthetic protocol IDs, tokens and PDF URLs.
  for(const records of [recovered.identity_review.candidates,
    [{id:'national-foundation',identifier:'CH05756',name:'American Civil Liberties Union Foundation, Inc.',raw_status:'Active',expiration:'2027-02-13'},
     {id:'georgia-foundation',identifier:'CH012441',name:'American Civil Liberties Union Foundation of Georgia, Inc.',raw_status:'Active',expiration:'2026-12-16'},
     {id:'national-union',identifier:'CH004137',name:'American Civil Liberties Union, Inc.',raw_status:'Active',expiration:'2028-12-02'}]]) {
    const selected=records[records.length===3?0:1];
    const complete={...recovered,matched_registry_identifier:selected.identifier,matched_registry_name:selected.name,
      identity_review:{...recovered.identity_review,token:'synthetic-complete-set',
        candidates:records.map(c=>({...c,decision:'',evidence_url:pdf}))}};
    const missing={...complete,evidence_url:'',identity_review:{...complete.identity_review,token:'synthetic-missing-set',
      candidates:complete.identity_review.candidates.map(c=>({...c,evidence_url:''}))}};
    const handed=await exercise(complete,missing);
    assert.equal(handed.calls,1,'recover missing evidence for the complete signed1–3 record set');
    assert.equal(handed.row.identity_review,complete.identity_review);
    const reordered={...complete,identity_review:{...complete.identity_review,
      candidates:[...complete.identity_review.candidates].reverse().map(c=>({...c,id:c.id+'-new-session'}))}};
    assert.equal((await exercise(reordered,missing)).row.identity_review,reordered.identity_review);
    for(const candidates of [complete.identity_review.candidates.slice(1),
      [...complete.identity_review.candidates,complete.identity_review.candidates[0]],
      complete.identity_review.candidates.map((c,i)=>i?c:{...c,evidence_url:''}),
      complete.identity_review.candidates.map((c,i)=>i?c:{...c,expiration:'2099-01-01'}),
      complete.identity_review.candidates.map((c,i)=>i?c:{...c,decision:'accept'})]) {
      assert.equal((await exercise({...complete,identity_review:{...complete.identity_review,candidates}},missing)).row,missing);
      controls++;
    }
    const partial={...missing,evidence_url:pdf,identity_review:{...missing.identity_review,
      candidates:missing.identity_review.candidates.map((c,i)=>({...c,evidence_url:i?'':pdf}))}};
    assert.equal((await exercise(complete,partial)).row.identity_review,complete.identity_review,
      'recover a missing alternative even when the selected record already has its snapshot');
  }
  // An empty optional review is an ordinary conclusive backend response in
  // the existing controller contract. The new review branch must not claim it.
  const ordinary=await exercise({...recovered,identity_review:{...recovered.identity_review,candidates:[]}});
  assert.equal(ordinary.row.status,recovered.status);
  assert.equal(ordinary.events[0].outcome,'recovered');
  // Real Saint John's full workflow returned two numberless exempt records
  // after a disclosed first-job transport abort. Required confirmation must
  // reach the user intact, without being mistaken for a conclusive match.
  const requiredFirst={...original,organization_name:"SAINT JOHN'S UNIVERSITY",ein:'453656162'};
  const required={...requiredFirst,confirmation_required:true,
    identity_review:{scope:'this_snapshot',token:'synthetic-required-controller-token',search_complete:true,exclusive:false,
      candidates:[{id:'source-entry-2016',identifier:'',name:"St. John's University",decision:'',evidence_url:pdf},
                  {id:'source-entry-2015',identifier:'',name:"St. John's University",decision:'',evidence_url:pdf}]}};
  const handed=await exercise(required,requiredFirst);
  assert.equal(handed.row.identity_review,required.identity_review,'required review keeps its fresh signed response');
  assert.equal(handed.row.confirmation_required,true);
  assert.equal(handed.row.success,false,'identity is still unconfirmed');
  assert.equal(handed.row.status,'Unable to Confirm');
  assert.equal(handed.events[0].outcome,'identity_review');
  for(const change of [{ein:'000000000'},{state:'NV'},{organization_name:'Different'},
    {confirmation_required:false},{status:'Not Registered'},{success:true},{identity_review_decision:'accept'},
    {identity_review:{...required.identity_review,search_complete:false}},
    {identity_review:{...required.identity_review,token:''}},
    {identity_review:{...required.identity_review,candidates:required.identity_review.candidates.map(c=>({...c,evidence_url:''}))}}]){
    assert.equal((await exercise({...required,...change},requiredFirst)).row,requiredFirst);controls++;
  }
  // Actual first-tab native-capture rejection 244 left both required signed
  // campus-conflict cards without PDFs and queued no evidence recovery.
  // This uses reconstructed public fields, synthetic tokens and URLs; the
  // full workflow separately verifies actual source capture and signatures.
  const requiredMissing={...required,identity_review:{...required.identity_review,
    token:'synthetic-required-missing',candidates:required.identity_review.candidates.map(c=>({...c,evidence_url:'',location:'Jamaica, NY 11439',raw_status:'Exempt'}))}};
  const requiredCaptured={...required,identity_review:{...required.identity_review,
    token:'synthetic-required-captured',candidates:requiredMissing.identity_review.candidates.map((c,i)=>({...c,
      id:'new-source-session-'+i,evidence_url:pdf,source_url:'https://verify.sos.ga.gov/verification/Details.aspx?result=new-'+i}))}};
  const requiredRecovered=await exercise(requiredCaptured,requiredMissing);
  assert.equal(requiredRecovered.calls,1,'required signed GA cards with missing PDFs must receive evidence recovery');
  assert.equal(requiredRecovered.row.identity_review,requiredCaptured.identity_review);
  assert.equal(requiredRecovered.row.status,'Unable to Confirm');
  assert.equal(requiredRecovered.row.confirmation_required,true);
  assert.ok(requiredRecovered.row.identity_review.candidates.every(c=>!c.decision));
  assert.equal((await exercise(requiredCaptured,requiredCaptured)).calls,0,'complete required evidence needs no retry');
  assert.equal((await exercise(requiredCaptured,{...requiredMissing,identity_review_decision:'reject'})).calls,0);
  const reverseRequired={...requiredCaptured,identity_review:{...requiredCaptured.identity_review,
    candidates:[...requiredCaptured.identity_review.candidates].reverse()}};
  assert.equal((await exercise(reverseRequired,requiredMissing)).row.identity_review,reverseRequired.identity_review);
  for(const change of [{ein:'000000000'},{state:'CA'},{organization_name:'Other'},
    {status:'Not Registered'},{success:true},{confirmation_required:false},{identity_review_decision:'accept'},
    {identity_review_evidence_final:true},{registration_date:'2099-01-01'},
    ...[{token:''},{scope:'other_snapshot'},{search_complete:false},{exclusive:true},
      {candidates:requiredCaptured.identity_review.candidates.slice(1)},
      {candidates:[requiredCaptured.identity_review.candidates[0],requiredCaptured.identity_review.candidates[0]]},
      ...['location','raw_status','identifier','name','ein','expiration','initial','license_category','decision','evidence_url']
        .map(key=>({candidates:requiredCaptured.identity_review.candidates.map((c,i)=>i?c:{...c,[key]:key==='evidence_url'?'':'changed'})}))]
      .map(r=>({identity_review:{...requiredCaptured.identity_review,...r}}))]) {
    assert.equal((await exercise({...requiredCaptured,...change},requiredMissing)).row,requiredMissing);
    controls++;
  }
  const partlyCaptured={...requiredMissing,identity_review:{...requiredMissing.identity_review,
    candidates:requiredMissing.identity_review.candidates.map((c,i)=>({...c,evidence_url:i?'':pdf}))}};
  assert.equal((await exercise(requiredCaptured,partlyCaptured)).row.identity_review,requiredCaptured.identity_review,
    'a missing alternative must recover without losing the already captured source');
  let liveRequired=requiredMissing,finishRetry,lateCommits=0;
  const pendingRunner=create({lookup:()=>new Promise(resolve=>{finishRetry=resolve;}),contains:row=>row===liveRequired,
    commit:()=>{lateCommits++;},statusLabel:row=>row.status,historyOnly:()=>false,rowBusy:()=>{},display:()=>{}});
  const pendingRequired=pendingRunner.start([requiredMissing],{});
  assert.equal(typeof finishRetry,'function');
  liveRequired={...requiredMissing,identity_review_decision:'reject'};
  finishRetry(requiredCaptured);await pendingRequired;
  assert.equal(lateCommits,0,'an evidence retry must not overwrite a newer user decision');
  console.log(JSON.stringify({controller_regressions:1,supplemental_protocol_controls:controls+1,
    concurrent_user_decision_regressions:1,partial_required_evidence_control:1,
    independently_evidenced_qualified_organizations:0,source:'observed field reconstruction; synthetic signature placeholder'}));
})().catch(error=>{console.error(error);process.exitCode=1;});
