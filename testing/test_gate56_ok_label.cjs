const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('an Oklahoma candidate found on retry is exported even without a snapshot', async () => {
  const context = vm.createContext({window:{}, Blob, TextEncoder, URL, AbortController, performance,
    location:{origin:'https://staging.example'}});
  for (const file of ['web-staging/identity-review.js','web-staging/excel-export.js','deployment/post-run-recovery.js'])
    vm.runInContext(fs.readFileSync(path.join(__dirname,'..',file),'utf8'),context);
  const ui=context.window.CCIdentityReview;
  const first={state:'OK',ein:'363258696',organization_name:'National Council of YMCAs',status:'Unable to Confirm',
    success:false,reason_code:'OK_SEARCH_INCOMPLETE'};
  const id='4312087813', source='https://business.sos.ok.gov/corp/charityDetail.aspx?id='+id;
  const retry={...first,reason_code:'OK_FILING_IDENTITY_REVIEW',comments:'Identity requires confirmation.',
    identity_review:{token:'fixture',exclusive:true,candidates:[{identifier:id,name:'National Council of YMCAs',source_url:source}]}};
  let row, calls=0;
  await context.createPostRunRecovery({lookup:()=>{calls++;return retry},contains:()=>true,commit:(_,r)=>{row=r},
    observe:()=>{},display:()=>{},rowBusy:()=>{},statusLabel:ui.statusLabel,historyOnly:ui.usesSearchHistoryOnly}).start([first],{});
  const workbook=async row=>Buffer.from(await context.window.CCExcelExport.build([row]).arrayBuffer()).toString('utf8');
  const xml=await workbook(row);
  assert.equal(calls,1);
  assert.equal(ui.statusLabel(row),'Confirm match');
  assert.match(xml,/>Awaiting identity confirmation</);
  assert.ok(xml.includes('Target="'+source+'"'));
  assert.match(xml,/>Snapshot unavailable</);
  for (const candidate of [{identifier:id,source_url:source,decision:'reject'},{identifier:id,source_url:source+'0'}]) {
    assert.doesNotMatch(await workbook({...row,identity_review:{...row.identity_review,candidates:[candidate]}}),/>Awaiting identity confirmation</);
  }
});

test('Oklahoma unavailable name-search form has the same label on screen and in both workbook sheets', async () => {
  const context = vm.createContext({ window: {}, Blob, TextEncoder, URL });
  for (const file of ['identity-review.js', 'excel-export.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../web-staging', file), 'utf8'), context);
  }
  const roster = require('./fixtures/gate55/LOCAL-70.json');
  assert.equal(new Set(roster.map(row => row.ein)).size, 70);
  const rows = roster.map(org => ({ organization_name: org.name, ein: org.ein, state: 'OK',
    status: 'Site Not Reachable', reason_code: 'PORTAL_ERROR', success: false,
    confirmation_required: false, error: 'Could not select Oklahoma Search by Name.' }));
  const label = context.window.CCIdentityReview.statusLabel;
  for (const row of rows) {
    assert.equal(label(row), 'Site Not Reachable');
    assert.equal(label({ ...row, status: 'Current', success: true }), 'Current');
    assert.equal(label({ ...row, error: 'Unexpected response' }), 'Review required');
    assert.equal(label({ ...row, identity_review: { candidates: [{}] } }), 'Confirm match');
  }
  const bytes = await context.window.CCExcelExport.build(rows).arrayBuffer();
  const xml = Buffer.from(bytes).toString('utf8');
  assert.equal((xml.match(/>Site Not Reachable</g) || []).length, 2 * rows.length);
});

