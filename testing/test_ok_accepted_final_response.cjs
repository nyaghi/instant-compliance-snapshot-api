const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const root=path.join(__dirname,'..');
const workerPath='deployment/staging_connector/ok-first-pass-worker.js';
const candidate=fs.readFileSync(path.join(root,workerPath),'utf8');
const baseline=execFileSync('git',['show','ee0e41c:'+workerPath],{cwd:root,encoding:'utf8',env:{...process.env,GIT_CONFIG_COUNT:'0'}});
const roster=process.env.CC_OK_TEST_ROSTER?JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')):[{name:'Tread Lightly, Inc.',ein:'870481456'}];
const origin='https://charityclarity-final-four-29-2.onrender.com';
const search='https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
// First-pass dispatch/read times are from retained ZB cases 01 and 03.
// Their final response tails are controlled counterfactuals, using the same
// organization's recovery tail. The unseen original response is not asserted.
const profiles={tread:{ready:[2117,16960,27252],retry:[13757,23234,31434],read:[16285,25989,33851]},
  viola:{ready:[2484,16298,28150],retry:[12338,22945,32844],read:[15294,26588,35463]},
  healthy:{ready:[100,1100,2100],retry:[400,1400,2400],read:[900,1900,2900]}};

async function run(source,org,profileName='viola',mode='negative',options={}){
  const p=options.profile||profiles[profileName],base=1797440000000;
  let clock=base,index=0,url=search,submits=0,retries=0,closed=0,captures=0,selected=false,cancelled=false;
  let click=0,retryClick=0,post=0;
  const terms=[org.name,org.name+' Foundation',org.name+' Fund'];
  if(mode==='two-terms')terms.pop();
  if(mode==='four-terms')terms.push(org.name+' Trust');
  const listeners=[],calls=[],stored={};
  const sender={id:'extension',frameId:0,url:origin,tab:{id:42,windowId:2}};
  const id='a'.repeat(36),filing=org.ein.replace(/\D/g,'');
  const invoke=(message,who=sender)=>new Promise(resolve=>listeners[0](message,who,resolve));
  const chrome={runtime:{id:'extension',onMessage:{addListener:fn=>listeners.push(fn)}},
    storage:{session:{get:async key=>({[key]:stored[key]}),remove:async key=>{delete stored[key];}}},
    tabs:{create:async info=>{assert.equal(info.active,false);url=info.url;return {id:9};},
      get:async()=>({id:9,url,status:'complete'}),remove:async()=>{closed++;},
      update:async(_,info)=>{assert.equal(_,9);url=info.url;if(url===search){index++;click=retryClick=post=0;}else selected=true;},
      sendMessage:async(tab,message)=>{
        if(tab===42){calls.push(message.action);return;}
        assert.equal(tab,9);
        if(message.command==='reset-search'){
          assert.equal(selected,false);index++;click=retryClick=post=0;return{phase:'dispatched'};
        }
        if(selected){
          if((mode==='detail-delay'&&clock-base<39000)||(mode==='source-detail-delay'&&clock-base<58000))return {};
          if(mode==='source-detail-verification'&&clock-base<68800)return {verification:true};
          return {result:{identifier:filing,name:['wrong-detail','source-wrong-detail'].includes(mode)?org.name+' Rival':org.name,rows:[]}};
        }
        const relative=clock-base,i=Math.min(index,2);
        if(message.command==='submit'){
          assert.equal(message.term,terms[index]);assert.equal(click,0);
          click=clock;submits++;
          return {phase:'dispatched',clicked:click};
        }
        if(message.command==='retry-rejected'){
          assert.equal(message.term,terms[index]);assert.equal(message.requireRefusal,true);
          assert.equal(retryClick,0);assert.ok(click>0);assert.ok(relative>=p.retry[i]);
          retries++;retryClick=clock;
          post=mode==='no-post'&&index===2?0:mode==='old-post'&&index===2?click-1:
            mode==='future-post'&&index===2?base+50000:clock;
          if(mode.startsWith('native-')&&index===2){
            post=0;
            const message={action:'ok-first-navigation',term:mode==='native-term'?'different':terms[index],
              dispatched:retryClick,at:mode==='native-future'?clock+1:mode==='native-stale'?clock-6000:clock};
            const who={id:mode==='native-extension'?'foreign':'extension',frameId:mode==='native-frame'?1:0,
              url:search,tab:{id:mode==='native-owner'?42:9}};
            listeners[0](message,who,()=>{});
          }
          // Observe navigation asynchronously, as the actual source reader can.
          return {phase:'dispatched',clicked:retryClick};
        }
        assert.equal(message.command,'inspect');
        if(!click)return relative>=p.ready[i]?{phase:'name'}:{phase:'waiting'};
        if(index===2&&mode==='cancel'&&!cancelled){cancelled=true;await invoke({action:'ok-first-pass',command:'cancel',id});}
        if(index===2&&mode==='foreign-cancel'&&!cancelled){cancelled=true;const denied=await invoke({action:'ok-first-pass',command:'cancel',id},{...sender,tab:{id:77}});assert.match(denied.error,/another tab/);}
        if(index===2&&mode==='changed-name')return {phase:'changed-name'};
        if(index===2&&mode==='changed-url'){url='https://example.org/repurposed';return {phase:'waiting'};}
        const firstDom={cancelled:click,refused:click+1,...(post?{postNavigation:post}:{}),...(retryClick?{retried:retryClick}:{} )};
        if(index===1&&mode==='source-no-refusal')delete firstDom.refused;
        if(index===1&&mode==='source-no-cancel')delete firstDom.cancelled;
        if(index===1&&mode==='source-accepted')return {phase:'verification',rejected:false,firstDom:{postNavigation:click}};
        if(index===1&&mode==='source-persistent')return {phase:'verification',rejected:true,firstDom};
        if(index===1&&mode==='source-cancel'&&relative>=34000&&!cancelled){cancelled=true;await invoke({action:'ok-first-pass',command:'cancel',id});}
        if(!retryClick)return relative>=p.retry[i]?{phase:'name',retryReady:true,firstDom}:
          {phase:'verification',rejected:true,firstDom};
        if((mode==='verification'&&index===2)||(mode==='first-incomplete'&&index===0))return {phase:'verification',firstDom};
        const readAt=mode==='too-late'&&index===2?45000:mode==='source-too-late'&&index===2?70000:p.read[i];
        if(relative<readAt)return {phase:'name',firstDom};
        const positive=['positive','wrong-detail','detail-delay','competing','source-positive','source-detail-delay','source-detail-verification','source-wrong-detail'].includes(mode)&&index===2;
        const rows=positive?[{id:filing,name:org.name,legalNameStatus:'legal in use'},
          ...(mode==='competing'?[{id:filing+'1',name:org.name,legalNameStatus:'legal in use'}]:[])]:[];
        return {phase:rows.length?'rows':'empty',rows,firstDom};
      }} };
  vm.runInNewContext(source,{chrome,URL,Date:{now:()=>clock},
    setTimeout:(fn,ms)=>{
      const next=[...p.ready,...p.retry,...p.read,39000].map(t=>base+t-clock).filter(t=>t>0);
      clock+=Math.max(1,Math.min(ms,...next));queueMicrotask(fn);
    },
    captureOklahomaDetail:async(_,record)=>{captures++;assert.equal(record.identifier,filing);return {result:{...record,image:'original-fixture'}};}});
  const result=await invoke({action:'ok-first-pass',command:'start',id,name:org.name,terms,
    ...(options.sourceWait?{sourceWait:'bounded-source-wait-v1'}:{})});
  return {result,elapsed:clock-base,submits,retries,closed,captures,calls};
}

if(require.main===module){
const proof=[];
test('500 distinct organizations: paired original/candidate timing replay completes the in-flight final response',async()=>{
  assert.equal(new Set(roster.map(x=>x.ein.replace(/\D/g,''))).size,roster.length);
  for(const org of roster){
    const timings={ein:org.ein,name:org.name};
    for(const profile of ['tread','viola']){
      const before=await run(baseline,org,profile),after=await run(candidate,org,profile);
      assert.equal(before.result.phase,'form-no-result',JSON.stringify(before));assert.equal(before.elapsed,33000);
      assert.equal(after.result.phase,'complete',JSON.stringify(after));assert.equal(after.result.receipts.length,3);
      assert.equal(after.submits,3);assert.equal(after.retries,3);assert.equal(after.closed,1);
      assert.ok(after.elapsed<38000);assert.ok(after.elapsed>=profiles[profile].read[2]);
      const last=after.result.firstSearch.following[1];
      assert.ok(last.finalResponseReadUntil<=1797440000000+38000);
      assert.equal(last.finalResponseReadUntil,last.retried+5000);
      timings[profile]={baseline_ms:before.elapsed,candidate_ms:after.elapsed,queries:3,explicit_refusal_retries:3};
    }
    proof.push(timings);
  }
  if(process.env.CC_OK_FINAL_PROOF)fs.writeFileSync(process.env.CC_OK_FINAL_PROOF,JSON.stringify({distinct_organizations:roster.length,live_queries:0,kind:'actual staging worker; controlled source timing counterfactual',organizations:proof},null,2));
});
test('healthy completion, final positive selection, detail time, and competing identities retain their decisions',async()=>{
  for(const org of roster){
    const healthy=await run(candidate,org,'healthy');assert.equal(healthy.result.phase,'complete');assert.ok(healthy.elapsed<33000);
    for(const mode of ['positive','detail-delay','competing','wrong-detail']){
      const x=await run(candidate,org,'viola',mode);
      if(mode==='competing'){assert.equal(x.result.phase,'competing-filings');assert.equal(x.captures,0);}
      else if(mode==='wrong-detail'){assert.match(x.result.error,/differs/);assert.equal(x.captures,0);}
      else {assert.equal(x.result.phase,'detail',JSON.stringify(x));assert.equal(x.captures,1);assert.equal(x.result.detail.name,org.name);}
      assert.equal(x.submits,3);assert.equal(x.retries,3);assert.equal(x.closed,1);
    }
  }
});
test('no navigation proof, verification, incomplete earlier coverage, and late responses cannot become complete negatives',async()=>{
  for(const org of roster){
    for(const mode of ['no-post','old-post','future-post','verification','first-incomplete','too-late','two-terms','four-terms']){
      const x=await run(candidate,org,'viola',mode);
      if(mode==='two-terms')assert.equal(x.result.phase,'complete');else assert.notEqual(x.result.phase,'complete',mode);
      assert.equal(x.captures,0);assert.ok(x.elapsed<=38000,mode);
      assert.ok(x.submits<=3);assert.ok(x.retries<=3);assert.equal(x.closed,1);
      if(['no-post','old-post','future-post','two-terms','four-terms'].includes(mode))assert.ok(x.elapsed<=33000);
    }
  }
});
test('stop, owner, name, and repurposed-tab protections survive the final-read window',async()=>{
  for(const org of roster){
    for(const mode of ['cancel','foreign-cancel','changed-name','changed-url']){
      const x=await run(candidate,org,'viola',mode);
      if(mode==='foreign-cancel')assert.equal(x.result.phase,'complete',JSON.stringify(x));
      else {assert.ok(x.result.error);assert.equal(x.captures,0);}
      if(mode==='changed-url')assert.equal(x.closed,0);else assert.ok(x.closed>=1);
      assert.ok(x.submits<=3);assert.ok(x.retries<=3);
    }
  }
});
test('500 organizations: native navigation evidence survives document replacement and rejects foreign or stale messages',async()=>{
  for(const org of roster){
    for(const mode of ['native-proof','native-term','native-future','native-stale','native-extension','native-frame','native-owner']){
      const x=await run(candidate,org,'viola',mode);
      assert.equal(x.result.phase,mode==='native-proof'?'complete':'form-no-result',mode);
      assert.equal(x.submits,3);assert.equal(x.retries,3);assert.equal(x.closed,1);
      if(mode!=='native-proof')assert.equal(x.elapsed,33000);
    }
  }
});
test('only the scoped worker capability enables the longer start watchdog; detail and legacy behavior stay bounded',async()=>{
  const ui=fs.readFileSync(path.join(root,'deployment/ok-first-pass-ui.js'),'utf8');
  for(const marker of [undefined,'0','true','1'])for(const command of ['start','resume','selected-detail','cancel']){
    const timers=[];let receiver;
    const window={addEventListener:(_,fn)=>{receiver=fn;},removeEventListener:()=>{},postMessage:message=>{
      receiver({source:window,origin,data:{channel:'cc-ok-first-response',callId:message.callId,response:{phase:'complete'}}});
    }};
    const ctx={window,document:{documentElement:{dataset:{ccOkAcceptedFinal:marker}}},location:{origin},
      crypto:{randomUUID:()=> 'id'},performance:{now:()=>0},setTimeout:(_,ms)=>{timers.push(ms);return 1;},clearTimeout:()=>{}};
    vm.runInNewContext(ui,ctx);await ctx.oklahomaMessage(command,{id:'run'});
    assert.deepEqual(timers,[command==='start'&&marker==='1'?40000:35000]);
  }
});
test('capability acknowledgement cannot authorize a source operation or reach a different frame/origin',()=>{
  let created=0;const listeners=[];
  vm.runInNewContext(candidate,{URL,chrome:{runtime:{id:'extension',onMessage:{addListener:fn=>listeners.push(fn)}},tabs:{create:()=>{created++;}}}});
  for(const sender of [{id:'extension',frameId:0,url:origin,tab:{id:42}},
    {id:'other',frameId:0,url:origin,tab:{id:42}},{id:'extension',frameId:1,url:origin,tab:{id:42}},
    {id:'extension',frameId:0,url:'https://example.org',tab:{id:42}},{id:'extension',frameId:0,url:origin}]){
    let reply;listeners[0]({action:'ok-final-response-capability'},sender,x=>reply=x);
    assert.equal(!!reply,sender.id==='extension'&&sender.frameId===0&&sender.url===origin&&!!sender.tab);
  }
  assert.equal(created,0);
});
test('bridge marker requires the exact acknowledgement, and expiration cancels the owned call',async()=>{
  const bridge=fs.readFileSync(path.join(root,'browser-connector/ok-recovery-bridge.js'),'utf8');
  for(const response of [null,{ok:true},{ok:false,capability:'accepted-final-response-v1'},
    {ok:true,capability:'old'},{ok:true,capability:'accepted-final-response-v1'}]){
    const document={documentElement:{dataset:{}}},frame={};let sent=0;
    vm.runInNewContext(bridge,{document,location:{origin},self:frame,top:frame,
      window:{addEventListener:()=>{}},chrome:{runtime:{id:'extension',onMessage:{addListener:()=>{}},
        sendMessage:async m=>{if(m.action!=='ok-final-response-capability')return;sent++;return response;}}}});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(sent,1);assert.equal(document.documentElement.dataset.ccOkAcceptedFinal,
      response?.ok===true&&response.capability==='accepted-final-response-v1'?'1':undefined);
  }
  const ui=fs.readFileSync(path.join(root,'deployment/ok-first-pass-ui.js'),'utf8');
  let expired,cancelled=0,removed=0;
  const window={addEventListener:()=>{},removeEventListener:()=>{removed++;},
    postMessage:m=>{if(m.command==='cancel')cancelled++;}};
  const context={window,location:{origin},document:{documentElement:{dataset:{ccOkAcceptedFinal:'1'}}},
    crypto:{randomUUID:()=> 'id'},performance:{now:()=>0},setTimeout:(fn,ms)=>{assert.equal(ms,40000);expired=fn;return 1;},clearTimeout:()=>{}};
  vm.runInNewContext(ui,context);
  const pending=context.oklahomaMessage('start',{id:'owned-run'});expired();
  assert.equal((await pending).phase,'connector-deadline');assert.equal(cancelled,1);assert.equal(removed,1);
});
test('current repair scope preserves server matching, query policy, certificate rules and every other state',()=>{
  const changed=execFileSync('git',['diff','--name-only','ee0e41c'],{cwd:root,encoding:'utf8',env:{...process.env,GIT_CONFIG_COUNT:'0'}}).trim().split(/\r?\n/).filter(name=>!name.startsWith('testing/'));
  assert.deepEqual(changed.sort(),['browser-connector/ok-recovery-bridge.js','deployment/lab_identity.py',
    'deployment/ok-first-pass-ui.js','deployment/staging_connector/ok-first-pass-worker.js','deployment/staging_connector/ok-search-page.js'].sort());
  for(const name of ['registry_snapshot_server.py','deployment/ok_first_pass.py','deployment/ok_verified_filing.py',
    'deployment/post-run-recovery.js','deployment/search_history.py','deployment/performance_lab.py',
    'browser-connector/ok-verified-detail.js',
    'deployment/staging_connector/dc-boss-discovery.js','deployment/staging_connector/desktop-source-bridge.js']){
    const old=execFileSync('git',['show','ee0e41c:'+name],{cwd:root,maxBuffer:32*1024*1024,env:{...process.env,GIT_CONFIG_COUNT:'0'}}).toString('utf8').replace(/\r\n/g,'\n');
    assert.equal(fs.readFileSync(path.join(root,name),'utf8').replace(/\r\n/g,'\n'),old,name);
  }
});
}
module.exports={run,roster,candidate};
