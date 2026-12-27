const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const window={};vm.runInNewContext(fs.readFileSync(__dirname+'/../web-staging/identity-review.js','utf8'),{window});
test('Arkansas unresolved Open standing uses Unable to Confirm and retains identity controls',()=>{
 const result={state:'AR',status:'Unable to Confirm',success:false,status_reason:'AR_OPEN_STANDING_UNVERIFIED'};
 assert.equal(window.CCIdentityReview.statusLabel(result),'Unable to Confirm');
 assert.equal(window.CCIdentityReview.statusLabel({...result,identity_review:{candidates:[{identifier:'source',decision:null}]}}),'Confirm match');
 assert.equal(window.CCIdentityReview.statusLabel({...result,status:'Current',success:true}),'Current');
 assert.equal(window.CCIdentityReview.statusLabel({...result,status:'Site Not Reachable',status_reason:'AR_INITIAL_SOURCE_UNREACHABLE',source_availability:{schema:1,kind:'source_error'}}),'Site Not Reachable');
});
