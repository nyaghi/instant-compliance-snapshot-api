const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const input=JSON.parse(fs.readFileSync(process.env.CC_OK_LABEL_INPUT500,'utf8'));
const env=vm.createContext({window:{},Blob,TextEncoder,URL,AbortController,performance,location:{origin:'https://staging.example'}});
for(const file of ['web-staging/identity-review.js','web-staging/excel-export.js','deployment/post-run-recovery.js'])
  vm.runInContext(fs.readFileSync(file,'utf8'),env);
(async()=>{
 assert.equal(input.rows.length,500);assert.equal(new Set(input.rows.map(r=>r.ein)).size,500);
 const ui=env.window.CCIdentityReview;let lookups=0,attempts=0,commits=0;
 for(const row of input.rows){
  assert.equal(ui.statusLabel(row),'Site Not Reachable');assert.equal(row.success,false);
  const original=JSON.stringify(row);let audit;
  const recovery=env.createPostRunRecovery({lookup:async()=>{lookups++;return {...row};},contains:()=>true,
    commit:()=>commits++,display:()=>{},rowBusy:()=>{},statusLabel:ui.statusLabel,
    historyOnly:ui.usesSearchHistoryOnly,observe:a=>audit=a});
  await recovery.start([row],{});
  assert.equal(audit.outcome,'unresolved');assert.equal(audit.attempts.length,2);
  attempts+=audit.attempts.length;assert.equal(JSON.stringify(row),original);
  const candidate={...row,identity_review:{token:'fixture',candidates:[{identifier:'4312345678',name:row.organization_name}]}};
  assert.equal(ui.statusLabel(candidate),'Confirm match');
  let candidateCalls=0;
  await env.createPostRunRecovery({lookup:()=>candidateCalls++,contains:()=>true,commit:()=>commits++,
    display:()=>{},rowBusy:()=>{},statusLabel:ui.statusLabel,historyOnly:ui.usesSearchHistoryOnly,observe:()=>{}}).start([candidate],{});
  assert.equal(candidateCalls,0);
 }
 assert.equal(lookups,1000);assert.equal(commits,0);
 const xml=Buffer.from(await env.window.CCExcelExport.build(input.rows).arrayBuffer()).toString('utf8');
 assert.equal((xml.match(/>Site Not Reachable</g)||[]).length,1000,'both workbook sheets retain the source-access label');
 const proof={passed:true,state:'OK',distinct_organizations:500,live_searches:0,workbook_status_cells:1000,
   existing_automatic_attempts:attempts,identity_reviews_preserved:500,unconfirmed_registration_statuses_published:0};
 if(process.env.CC_OK_LABEL_UI_PROOF500)fs.writeFileSync(process.env.CC_OK_LABEL_UI_PROOF500,JSON.stringify(proof,null,2));
 console.log(JSON.stringify(proof));
})().catch(error=>{console.error(error);process.exitCode=1;});
