const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('state results and candidate evidence distinguish applied Georgia records and pending decisions', async () => {
  const context = vm.createContext({window:{}, Blob, TextEncoder, URL, location:{origin:'https://staging.example'}});
  for (const file of ['identity-review.js','excel-export.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../web-staging',file),'utf8'),context);
  }
  const cases = process.env.CC_TN_ROSTER ? JSON.parse(fs.readFileSync(process.env.CC_TN_ROSTER)).slice(0,100) : [{name:'Test Foundation',ein:'00-0000001'}];
  const evidence_url = '/state-snapshots/'+'a'.repeat(64)+'.pdf';
  for (const org of cases) {
    const candidate={identifier:'GA100',name:org.name,evidence_url};
    const row={state:'GA',organization_name:org.name,ein:org.ein,status:'Exempt',success:true,
      matched_registry_identifier:candidate.identifier,matched_registry_name:org.name,identity_review:{candidates:[candidate]}};
    const report = async r => Buffer.from(await context.window.CCExcelExport.build([r]).arrayBuffer()).toString('utf8');
    assert.match(await report(row),/>Registry match used in State Results</);
    assert.match(await report(row),/>Exempt</);
    assert.match(await report({...row,confirmation_required:true,success:false,status:'Needs Review'}),/>Awaiting identity confirmation</);
    assert.match(await report({...row,matched_registry_identifier:'GA101'}),/>Awaiting identity confirmation</);
  }
  for(const reason of ['NY_CONNECTOR_REGISTRY_TN_DETAIL_RESPONSE_PENDING','NY_CONNECTOR_REGISTRY_TN_DETAIL_TRANSFER_FAILED','NY_CONNECTOR_TN_VERIFICATION_OR_FORM_PENDING']){
    assert.equal(context.window.CCIdentityReview.usesIncompleteSearchHistory({state:'TN',status_reason:reason,success:false}),true);
  }
});
