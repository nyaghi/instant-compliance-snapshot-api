const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),cp=require('node:child_process');
const root=path.join(__dirname,'..');
const captures=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/targeted-seven-20261224/ok-live-confirmation-responses.json'),'utf8'));
function ui(source){const context={window:{}};vm.createContext(context);vm.runInContext(source,context);return context.window.CCIdentityReview;}
const candidate=ui(fs.readFileSync(path.join(root,'web-staging/identity-review.js'),'utf8'));
const old=ui(cp.execFileSync('git',['show','d9c9635:web-staging/identity-review.js'],{cwd:root,env:{...process.env,GIT_CONFIG_COUNT:'0'}}).toString());
test('actual accepted Oklahoma identity displays its unresolved filing status and undo restores confirmation',()=>{
 const accepted=captures.find(c=>c.packet.request.action==='accept').packet.response;
 const undone=captures.find(c=>c.packet.request.action==='clear').packet.response;
 assert.equal(accepted.status,'Unable to Confirm');assert.equal(accepted.success,false);assert.equal(accepted.computed_due_date,'');
 assert.equal(old.statusLabel(accepted),'Review required');
 assert.equal(candidate.statusLabel(accepted),'Identity confirmed; filing status unverified');
 assert.equal(candidate.statusLabel(undone),'Confirm match');
 assert.ok(accepted.evidence_url&&accepted.identity_review.candidates.some(c=>c.decision==='accept'&&c.evidence_url===accepted.evidence_url));
});
test('supplemental incomplete-rejection and mismatched-selection controls do not imply a filing conclusion',()=>{
 const source=captures.find(c=>c.packet.request.action==='accept').packet.response;
 const rejected=structuredClone(source);rejected.matched_registry_identifier='';rejected.identity_review.search_complete=false;
 for(const c of rejected.identity_review.candidates)c.decision='reject';
 assert.equal(candidate.statusLabel(rejected),'Registry check incomplete');
 const mismatched=structuredClone(source);mismatched.matched_registry_identifier='unrelated';
 assert.notEqual(candidate.statusLabel(mismatched),'Identity confirmed; filing status unverified');
});
