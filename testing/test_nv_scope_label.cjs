const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process');
const source=fs.readFileSync(__dirname+'/../web-staging/identity-review.js','utf8');
const load=text=>{const window={};vm.runInNewContext(text,{window});return window.CCIdentityReview;};
const current=load(source);
const prior=load(cp.execFileSync('git',['show','e0830f517b99a9a34b99f34bfb9f9be7b374592e:web-staging/identity-review.js'],{encoding:'utf8'}));
test('Nevada unresolved scope uses clear inconclusive language',()=>{
 const result={state:'NV',status:'Unable to Confirm',success:false,reason_code:'PORTAL_ERROR',source_note:"Nevada returned a matching entity in a registration category that could not be interpreted safely."};
 assert.equal(prior.statusLabel(result),'Review required');
 assert.equal(current.statusLabel(result),'Unable to Confirm');
 assert.equal(current.statusLabel({...result,identity_review:{candidates:[{identifier:'source',decision:null}]}}),'Confirm match');
 assert.equal(current.statusLabel({...result,status:'Site Not Reachable',status_reason:'NY_CONNECTOR_REGISTRY_NV_SEARCH_SOURCE_ERROR'}),'Site Not Reachable');
});
test('other states and conclusive Nevada outcomes retain existing labels',()=>{
 for(const state of 'AK AL AR CA CO CT DC FL GA HI IL KS KY LA MA MD ME MI MN MS NC ND NH NJ NM NY OH OK OR PA RI SC TN VA WA WI WV'.split(' ')){
  for(const status of ['Unable to Confirm','Site Not Reachable','Current','Not Registered']){
   const value={state,status,success:status==='Current'||status==='Not Registered'};
   assert.equal(current.statusLabel(value),prior.statusLabel(value));
  }
 }
 for(const status of ['Current','Upcoming Filing','Delinquent','Exempt','Not Registered','Closed / Withdrawn / Canceled']){
  const result={state:'NV',status,success:true};assert.equal(current.statusLabel(result),prior.statusLabel(result));
 }
});
