const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const win = {};
vm.runInNewContext(fs.readFileSync(path.join(root,'web-staging/identity-review.js'),'utf8'), {window:win});
const create = vm.runInNewContext(fs.readFileSync(path.join(root,'deployment/post-run-recovery.js'),'utf8')+
  '\ncreatePostRunRecovery', {AbortController,performance,
    setTimeout:(done, delay) => { assert.ok(delay > 9000 && delay <= 10000); return setTimeout(done, 0); },clearTimeout});
const pdf = '/state-snapshots/'+'a'.repeat(64)+'.pdf';
const history = '/state-evidence/'+'b'.repeat(64)+'/search-history.pdf';

function harness(first, lookup) {
  const state = {row:first, events:[], calls:0, notices:[]};
  state.runner = create({lookup:async (...args) => { state.calls++; return lookup(...args); },
    contains:row => state.row === row, commit:(_, row) => { state.row=row; },
    observe:e => state.events.push(e), display:s => state.notices.push(s),
    rowBusy:(row,busy) => { assert.equal(state.runner.isRetrying(row),busy); },
    statusLabel:win.CCIdentityReview.statusLabel,historyOnly:win.CCIdentityReview.usesSearchHistoryOnly});
  return state;
}
async function test(base) {
  const failed = {...base,status:'Unable to Confirm',success:false,reason_code:'OK_SEARCH_INCOMPLETE'};
  const good = {...base,status:'Current',success:true,evidence_url:pdf};
  if (base.state === 'OK') {
    const row = {...failed, reason_code:'OK_CERTIFICATE_READ_INCOMPLETE'};
    const review = {token:'signed-fixture',scope:'this_snapshot',candidates:[{id:'file',name:base.organization_name}]};
    const attempts = [];
    const h = harness(row, async (source, context, signal, finalStatusRetry) => {
      attempts.push(finalStatusRetry);
      return finalStatusRetry ? {...row, reason_code:'OK_CERTIFICATE_IDENTITY_REVIEW', identity_review:review} : row;
    });
    await h.runner.start([row], {});
    assert.deepEqual(attempts,[false,true]);
    assert.equal(h.row.identity_review,review);
    assert.equal(h.events[0].outcome,'identity_review');
    assert.equal(win.CCIdentityReview.statusLabel(h.row),'Confirm match');
    const accepted = {...h.row,certificate_url:'https://business.sos.ok.gov/CharityDocs/123.pdf',
      identity_review:{...review,candidates:[{...review.candidates[0],decision:'accept'}]}};
    assert.equal(win.CCIdentityReview.statusLabel(accepted),'Identity confirmed; expiration unverified');
  }
  if (base.state === 'NV') {
    const review = {token:'signed-fixture',scope:'this_snapshot',candidates:[{id:'1',name:base.organization_name}]};
    for (const [next,expected] of [
      [{...failed,identity_review:review},true],
      [{...failed,identity_review:{...review,token:''}},false],
      [{...failed,ein:'000000000',identity_review:review},false]
    ]) {
      const h=harness(failed,()=>next); await h.runner.start([failed],{});
      assert.equal(h.row.identity_review === review, expected);
      if (expected) assert.equal(h.events[0].outcome,'identity_review');
    }
  }
  if (base.state === 'GA') {
    const c = {id:'first-session',identifier:base.matched_registry_identifier, name:base.organization_name};
    const review = {scope:'this_snapshot',token:'synthetic-missing-evidence',search_complete:true,exclusive:false,candidates:[c]};
    const row = {...good, matched_registry_name:c.name, evidence_url:'', identity_review:review};
    const fresh = {...row,evidence_url:pdf,identity_review:{...review,token:'synthetic-recovered-evidence',
      candidates:[{...c,id:'new-source-session',evidence_url:pdf}]}};
    const saved = harness(row,()=>fresh);
    await saved.runner.start([row],{});
    assert.equal(saved.row.evidence_url,pdf);
    assert.equal(saved.row.identity_review.candidates[0].evidence_url,pdf);
    assert.equal(saved.row.identity_review,fresh.identity_review,'keep the new evidence with its signed review');
    for (const changed of [{...fresh,ein:'000000000'}, {...fresh,status:'Exempt'}, {...fresh,computed_due_date:'2028-12-11'},
        {...fresh,matched_registry_identifier:'different'}, {...fresh,confirmation_required:true}]) {
      const h=harness(row,()=>changed); await h.runner.start([row],{}); assert.equal(h.row,row);
    }
    for (const protectedRow of [fresh,{...row,confirmation_required:true},{...row,identity_review_decision:'accept'},
        {...row,identity_review:{candidates:[c,c]}},{...row,identity_review:{candidates:[{...c,decision:'reject'}]}}]) {
      const h=harness(protectedRow,()=>fresh); await h.runner.start([protectedRow],{}); assert.equal(h.calls,0);
    }
  }
  for (const [first, next, calls, changed] of [
    [{...failed,status:'Site Not Reachable',reason_code:base.state+'_SEARCH_ACCESS_DENIED'},good,1,true],
    [failed,good,1,true], [failed,failed,base.state==='OK'?2:1,false], [failed,{...good,ein:'000000000'},1,false],
    [failed,{...good,state:'ZZ'},1,false], [good,good,0,false],
    [{...failed,reason_code:'AR_SOURCE_MAINTENANCE'},good,0,false],
    [{...failed,identity_review:{candidates:[{id:'one'}]}},good,0,false],
    [{...failed,confirmation_required:true},good,0,false],
    [{...good,evidence_url:''},good,1,true],
    [{...good,evidence_url:''},{...good,matched_registry_identifier:'different'},1,false],
    [{...good,evidence_url:''},{...good,status:'Delinquent'},1,false],
    [{...good,status:'Not Registered',evidence_url:''},{...good,status:'Not Registered',search_history_url:history},1,true],
    [{...good,status:'Not Registered',search_history_url:history},good,0,false]
  ]) {
    const h=harness(first,()=>next);
    await h.runner.start([first],{});
    assert.equal(h.calls,calls); assert.equal(h.row!==first,changed);
    if (changed) assert.equal(h.row._request_id,first._request_id);
    if (calls) assert.equal(h.events[0].outcome,changed?'recovered':'unresolved');
  }
  if (base.state==='OK') {
    const candidate = {id:'filing-1',identifier:'4312087813',name:base.organization_name,
      source_url:'https://business.sos.ok.gov/corp/charityDetail.aspx?id=4312087813',decision:''};
    const review = {token:'test-signed-review',scope:'this_snapshot',exclusive:true,candidates:[candidate]};
    const retry = {...failed,reason_code:'OK_FILING_IDENTITY_REVIEW',identity_review:review,
      comments:'Compare the filing with the organization.',search_history_url:history};
    for (const sequence of [[retry],[failed,retry]]) {
      let n=0;
      const saved=harness(failed,()=>sequence[n++]);
      await saved.runner.start([failed],{});
      assert.equal(saved.row.identity_review,review);
      assert.equal(win.CCIdentityReview.statusLabel(saved.row),'Confirm match');
      assert.equal(saved.row.search_history_url,history);
      assert.equal(saved.events[0].outcome,'identity_review');
      await saved.runner.start([saved.row],{});
      assert.equal(saved.calls,sequence.length);
    }
    for (const other of [{...retry,ein:'000000000'}, {...retry,state:'MI'},
      {...retry,identity_review:{...review,token:''}}, {...retry,identity_review:{...review,candidates:[]}}]) {
      const saved=harness(failed,()=>other);
      await saved.runner.start([failed],{});
      assert.equal(saved.row.identity_review,undefined);
    }
    for (const final of [good, {...failed,reason_code:'OK_CERTIFICATE_READ_INCOMPLETE'}]) {
      const queued = {...failed, reason_code:'OK_CERTIFICATE_READ_INCOMPLETE',ok_document_retry_id:'bound-document'};
      const seen=[];
      const h=harness(failed,source=>{seen.push(source.ok_document_retry_id);return seen.length===1?queued:final;});
      await h.runner.start([failed],{});
      assert.deepEqual(seen,[undefined,'bound-document']);
      assert.equal(h.calls,2);
      assert.ok(h.notices.includes('Retrying Oklahoma (2 of 2)…'));
      assert.equal(h.events[0].outcome,final===good?'recovered':'unresolved');
    }
    let responses = [failed,good];
    const h=harness(failed,()=>responses.shift());
    await h.runner.start([failed],{});
    assert.equal(h.calls,2); assert.equal(h.row.status,'Current');
    assert.equal(h.events[0].attempts.length,2); assert.equal(h.events[0].outcome,'recovered');
    for (const next of [{...failed,confirmation_required:true},{...failed,state:'CT'},
      {...failed,ein:'000000000'},{...failed,source_availability:{terminal:true}},
      {...failed,reason_code:'OK_DETAIL_VERIFICATION_PENDING'}]) {
      const stopped=harness(failed,()=>next); await stopped.runner.start([failed],{});
      assert.equal(stopped.calls,1); assert.equal(stopped.row,failed);
    }
  }
  if (base.state==='MS') {
    const partial = {...failed,reason_code:'MS_PARTIAL_SEARCH_DENIED',status_reason:'NY_CONNECTOR_MS_SEARCH_DENIED'};
    const preserved = harness(partial,()=>partial);
    await preserved.runner.start([partial],{});
    assert.equal(preserved.calls,1);
    assert.equal(preserved.row,partial);
    assert.equal(win.CCIdentityReview.statusLabel(partial),'Registry check incomplete');
    const interrupted = {...failed,reason_code:'MS_SEARCH_INTERRUPTED'};
    for (const final of [good,interrupted]) {
      const responses = [interrupted,final];
      const h = harness(interrupted,()=>responses.shift());
      await h.runner.start([interrupted],{});
      assert.equal(h.calls,2);
      assert.equal(h.events[1].retry_number,2);
      assert.equal(h.row.status,final.status);
    }
    const deferred = {...failed,status:'Site Not Reachable',reason_code:'MS_SEARCH_COOLDOWN'};
    const terminal = harness(deferred,()=>good);
    await terminal.runner.start([deferred],{});
    assert.equal(terminal.calls,0);
    const denied = {...failed,status:'Site Not Reachable',reason_code:'MS_SEARCH_ACCESS_DENIED'};
    for (const next of [good,denied,deferred,interrupted]) {
      const h = harness(denied,()=>next);
      await h.runner.start([denied],{});
      assert.equal(h.calls,1);
      if (next !== good) assert.equal(h.row,denied);
      assert.equal(h.events[0].outcome,next === good ? 'recovered' : 'unresolved');
      if (next === good) assert.equal(h.row.evidence_url,pdf);
    }
  }
}
async function checkHandoff(org, cancel = false) {
  const rows = ['OK','CT','OR'].map(state => ({state, ein:org.ein, organization_name:org.name,
    status:state === 'OR' ? 'Site Not Reachable' : 'Unable to Confirm',
    reason_code:state === 'OK' ? 'OK_SEARCH_INCOMPLETE' : '', _request_id:state}));
  const calls = [], committed = [], events = [];
  let release;
  const runner = create({
    lookup:async (row, context, signal) => {
      calls.push(row.state);
      if (calls.length === 1) {
        await new Promise(resolve => { release=resolve; });
        return row;
      }
      return {...row, status:'Not Registered', success:true, search_history_url:history};
    },
    contains:row=>rows.includes(row), commit:(row,next)=>committed.push(next),
    observe:e=>events.push(e), display:()=>{}, rowBusy:()=>{},
    statusLabel:win.CCIdentityReview.statusLabel, historyOnly:win.CCIdentityReview.usesSearchHistoryOnly
  });
  const done = runner.start(rows,{});
  const duplicate = () => assert.fail('Duplicate lookup');
  const click = runner.retryRow(rows[2],duplicate);
  assert.equal(runner.retryRow(rows[2],duplicate),click);
  assert.deepEqual(calls,['OK','CT','OR']);
  if (cancel) runner.stop('new run starting');
  release();
  await Promise.all([click,done]);
  assert.deepEqual(calls,cancel ? ['OK','CT','OR'] : ['OK','CT','OR','OK']);
  assert.deepEqual(new Set(committed.map(r=>r._request_id)),new Set(cancel ? [] : ['OK','OR','CT']));
  assert.ok(committed.every(r=>r.search_history_url===history));
  if (cancel) {
    assert.equal(events.length,3);
    assert.ok(events.every(e=>e.outcome==='cancelled' && e.cancel_reason==='new run starting'));
  }
  let finishManual;
  const manual=runner.retryRow(rows[2],()=>new Promise(resolve=>{finishManual=resolve;}));
  assert.equal(runner.retryRow(rows[2],duplicate),manual);
  await runner.start([rows[2]],{});
  finishManual(); await manual;
  assert.equal(calls.filter(state=>state==='OR').length,1);
}
async function checkDocumentRetries(org) {
  const actions=[], notices=[], dispatches=[];
  const context={AbortSignal,performance,setTimeout:()=>1,clearTimeout:()=>{},
    fetch:async (_url,options)=>{
      const q=JSON.parse(options.body);actions.push(q.action);
      if(q.action==='ok-first-start') return {ok:true,json:async()=>({id:'test-id',token:'test-token',terms:[org.name]})};
      assert.equal(q.token,'test-token');assert.equal(q.outcome.detail.identifier,'12345');
      const phase=actions.filter(a=>a==='ok-first-finish').length;
      return {ok:true,json:async()=>({state:'OK',ein:org.ein,organization_name:org.name,
        status:phase===3?'Current':'Unable to Confirm',success:phase===3,
        reason_code:phase===3?'OK_VERIFIED_CERTIFICATE':'OK_CERTIFICATE_READ_INCOMPLETE',evidence_url:phase===3?pdf:''})};
    }};
  const lookup=vm.runInNewContext(fs.readFileSync(path.join(root,'deployment/ok-first-pass-ui.js'),'utf8')+
    ';oklahomaMessage=async function(){observeDispatch();return {detail:{identifier:"12345"}}};oklahomaLookupOnce',
    {...context,observeDispatch:()=>dispatches.push(1)});
  const opts={apiBase:'',name:org.name,ein:org.ein,aliases:[],credentials:{device_id:'device',email:'test@example.org'}};
  const row=await lookup(opts);
  const h=harness(row,source=>lookup({...opts,ein:source.ein.replace('-',''),documentRetryId:source.ok_document_retry_id,trace:s=>notices.push(s)}));
  await h.runner.start([row],{});
  assert.equal(h.row.status,'Current');assert.equal(dispatches.length,1);assert.equal(notices.filter(n=>n==='Oklahoma certificate recovery started').length,2);
  assert.deepEqual(actions,['ok-first-start','ok-first-finish','ok-first-finish','ok-first-finish']);
  assert.equal(h.events[0].attempts.length,2);
}
async function checkSelectedRetry(org) {
  const dispatches=[];
  const id='4300000000', token='test-token';
  const receipts=[{term:org.name,phase:'rows',rows:[{id,name:org.name}],paged:false,assisted:false}];
  const mock=async(cmd,request)=>{
    dispatches.push(cmd);
    if(cmd==='selected-detail'){
      assert.equal(request.filing,id);
      return {phase:'detail',detail:{identifier:id,name:org.name},receipts:[]};
    }
    return {phase:'connector-deadline',filing:id,stage:'reading',selected:{id,name:org.name,receipts}};
  };
  let starts=0,finishes=0;
  const lookup=vm.runInNewContext(fs.readFileSync(path.join(root,'deployment/ok-first-pass-ui.js'),'utf8')+
    ';oklahomaMessage=mock;oklahomaLookupOnce',
    {mock,document:{documentElement:{dataset:{ccOkSelectedDetail:'1'}}},crypto:require('node:crypto').webcrypto,
     performance,AbortSignal,setTimeout:()=>1,clearTimeout:()=>{},fetch:async(url,options)=>{
       const q=JSON.parse(options.body);
       if(q.action==='ok-first-start'){starts++;return {ok:true,json:async()=>({id:'test-id',token,terms:[org.name]})};}
       assert.equal(q.token,token);assert.deepEqual(q.outcome.receipts,receipts);
       assert.equal(q.outcome.detail.identifier,id);finishes++;
       return {ok:true,json:async()=>({state:'OK',ein:org.ein,status:'Current',reason_code:'OK_VERIFIED_CERTIFICATE'})};
     }});
  const opts={apiBase:'',name:org.name,ein:org.ein,aliases:[],credentials:{device_id:'device',email:'test@example.org'}};
  const first=await lookup(opts);
  assert.equal(first.reason_code,'OK_CONNECTOR_DEADLINE');
  const next=await lookup({...opts,documentRetryId:first.ok_document_retry_id});
  assert.equal(next.status,'Current');assert.deepEqual(dispatches,['start','selected-detail']);
  assert.equal(starts,1);assert.equal(finishes,1);
}

async function reviewDuringRecovery(org) {
  const rows=['AL','ND','OK','TN'].map(state=>({state,ein:org.ein,organization_name:org.name,
    status:state==='AL'?'Current':'Unable to Confirm',evidence_url:state==='AL'?pdf:''}));
  const pending=new Map(), saved=new Map(rows.map(row=>[row.state,row])), events=[];
  const runner=create({lookup:(row,context,signal)=>new Promise(resolve=>pending.set(row.state,{resolve,signal})),
    contains:row=>saved.get(row.state)===row,commit:(row,next)=>saved.set(row.state,next),
    observe:e=>events.push(e), display:()=>{}, rowBusy:()=>{}, statusLabel:r=>r.status,historyOnly:()=>false});
  const batch=runner.start(rows,{});
  assert.deepEqual([...pending.keys()],['ND','OK','TN']);
  await runner.reviewRow(rows[0],'accept',()=>saved.set('AL',{...rows[0],identity_review_decision:'accept'}));
  assert.ok([...pending.values()].every(x=>!x.signal.aborted));
  const reviewed = runner.reviewRow(rows[3],'reject',()=>saved.set('TN',{...rows[3],identity_review_decision:'reject'}));
  assert.ok(pending.get('TN').signal.aborted);
  assert.ok(!pending.get('OK').signal.aborted && !pending.get('ND').signal.aborted);
  for(const row of rows.slice(1)) pending.get(row.state).resolve({...row,status:'Current',success:true,evidence_url:pdf});
  await Promise.all([reviewed,batch]);
  assert.equal(saved.get('AL').identity_review_decision,'accept');
  assert.equal(saved.get('TN').identity_review_decision,'reject');
  assert.equal(saved.get('OK').status,'Current');assert.equal(saved.get('ND').status,'Current');
  assert.deepEqual(events.filter(e=>e.outcome==='cancelled').map(e=>e.cancel_reason),['identity review: reject (TN)']);
}

async function main() {
  const roster = process.argv[2] ? JSON.parse(fs.readFileSync(process.argv[2],'utf8').replace(/^\uFEFF/,'')) :
    [{name:'Example',ein:'123456789'}];
  const states='AK AL AR CA CO CT DC FL GA HI IL KS KY LA MA MD ME MI MN MS NC ND NH NJ NM NV NY OH OK OR PA RI SC TN VA WA WI WV'.split(' ');
  assert.equal(new Set(states).size,38);
  for (const org of roster) { await reviewDuringRecovery(org); await checkHandoff(org); await checkDocumentRetries(org); await checkSelectedRetry(org); }
  await checkHandoff(roster[0],true);
  for(const org of roster) for(const state of states) {
    await test({organization_name:org.name,ein:org.ein,state,matched_registry_identifier:'record-1',_request_id:'original'});
  }
  const blockedStates = ['FL','NV','OK','PA'];
  const pending = new Map(),updates = [];
  const testRows=blockedStates.map(state=>({state,ein:'123456789',status:'Unable to Confirm'}));
  const lanes=create({lookup:row=>new Promise(resolve=>pending.set(row.state,resolve)),
    contains:row=>testRows.includes(row),commit:(_,row)=>updates.push(row.state),display:()=>{},rowBusy:()=>{},
    statusLabel:r=>r.status,historyOnly:()=>false,observe:()=>{}});
  const batch=lanes.start(testRows,{});
  assert.deepEqual([...pending.keys()],blockedStates);
  const finish=i=>pending.get(blockedStates[i])({...testRows[i],status:'Current',success:true});
  finish(2);finish(3);
  await Promise.all(testRows.slice(2).map(row=>lanes.retryRow(row,()=>assert.fail('duplicate'))));
  assert.deepEqual(updates,['OK','PA']);
  finish(0);finish(1);await batch;
  assert.deepEqual(updates,['OK','PA','FL','NV']);
  let complete;
  const row={state:'OK',ein:'123456789',status:'Unable to Confirm',success:false};
  const h=harness(row,()=>new Promise(resolve=>{complete=resolve;}));
  const first=h.runner.start([row],{}); assert.equal(h.runner.start([row],{}),undefined);
  assert.equal(h.runner.isRetrying(row),true);
  assert.equal(h.runner.isRetrying({...row}),false);
  const stopped=h.runner.stop('new run starting'); complete({...row,status:'Current',success:true});
  await Promise.all([first,stopped]); assert.equal(h.row,row); assert.equal(h.events[0].outcome,'cancelled');
  assert.equal(h.runner.isRetrying(row),false);
  assert.equal(h.events[0].cancel_reason,'new run starting');
  const verifiedTie={...row,reason_code:'OK_FILING_PERIOD_REVIEW',evidence_url:pdf};
  const review=harness(verifiedTie,()=>assert.fail('a verified filing conflict cannot be resolved by searching again'));
  await review.runner.start([verifiedTie],{});
  assert.equal(review.calls,0);
  console.log(roster.length+' organizations x '+states.length+' states x 14 controlled cases passed; overlap and cancellation passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
