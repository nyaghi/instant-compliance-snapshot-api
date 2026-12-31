// Actual first-pass pixel omissions -> the deployed recovery controller.
// Component replay only; no extra organizations or source-parser qualification.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const fixture = JSON.parse(fs.readFileSync(path.join(__dirname,
  'fixtures/practical-pixel-recovery-20261231/vassar.json'), 'utf8'));
const create = vm.runInNewContext(fs.readFileSync(path.join(root,
  'deployment/post-run-recovery.js'), 'utf8') + '\ncreatePostRunRecovery', {
  AbortController, performance, clearTimeout,
  setTimeout: (done, delay) => { assert.ok(delay > 0 && delay <= 10000); return setTimeout(done, 0); }
});
function harness(first, lookup) {
  const h = {row:first, calls:0, events:[]};
  h.runner = create({lookup: async (...args) => { h.calls++; return lookup(...args); },
    contains: row => row === h.row, commit: (_, next) => { h.row = next; },
    historyOnly: () => false, statusLabel: row => row.status,
    rowBusy: () => {}, display: () => {}, observe: event => h.events.push(event)});
  return h;
}
(async () => {
  let checks = 0;
  for (const source of fixture.cases) {
    assert.equal(source.first_event.evidence_link_present, false);
    assert.equal(source.first.status, source.recovered.status);
    const h = harness(source.first, () => source.recovered);
    await h.runner.start([source.first], {});
    assert.equal(h.calls, 1);
    assert.equal(h.row.evidence_url, source.recovered.evidence_url);
    for (const field of ['state','ein','status','matched_registry_name','matched_registry_identifier','comments']) {
      assert.equal(h.row[field], source.first[field]);
    }
    assert.equal(h.events[0].kind, 'evidence');
    checks++;
    // Deliberately altered supplemental protocol controls are not source cases.
    for (const change of [{ein:'000000000'}, {state:'ZZ'},
      {matched_registry_identifier:'wrong-record'}, {status:'Unknown'}, {evidence_url:''}]) {
      const blocked = harness(source.first, () => ({...source.recovered, ...change}));
      await blocked.runner.start([source.first], {});
      assert.equal(blocked.row, source.first);
      assert.equal(blocked.row.evidence_url, '');
      checks++;
    }
  }
  console.log(JSON.stringify({passed_checks:checks,real_source_backed_controller_cases:4,
    real_distinct_organizations:1,qualified_organization_credit:0,
    execution:'Component replay of unchanged deployed recovery controller; no fresh source or browser claim'}));
})().catch(error => { console.error(error); process.exitCode = 1; });
