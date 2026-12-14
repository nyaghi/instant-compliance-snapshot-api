const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const script = fs.readFileSync(path.join(__dirname, '../browser-connector/ok-first-pass-worker.js'), 'utf8');
const roster = process.env.CC_OK_TEST_ROSTER ? JSON.parse(fs.readFileSync(process.env.CC_OK_TEST_ROSTER,'utf8').replace(/^\uFEFF/,'')) : [{name:'Example Charity',ein:'12-3456789'}];

async function run(org, mode) {
  let clock = 0, submitted = 0, closed = 0, seenAt = 0, listener;
  let url, selected = false, reloads = 0, announced = false;
  const id = org.ein.replace(/\D/g,'');
  const submittedName = mode==='suffix' ? org.name+', Inc.' : org.name;
  const origin = 'https://charityclarity-final-four-29-2.onrender.com';
  const tabs = {
    create: async info => {url=info.url; assert.equal(info.active,false); return {id:9};},
    update: async (_,info) => {
      if(mode==='navigation-handoff'){
        assert.ok(announced,'filing selection must reach the owner before a slow navigation');
        clock+=15200;
      }
      url=info.url; selected=true; seenAt=clock;
    },
    get: async () => ({id:9,url,status:selected && mode==='detail-loading'?'loading':'complete'}),
    remove: async () => {closed++;},
    reload: async tabId => {assert.equal(tabId,9); assert.equal(submitted,0); reloads++;},
    sendMessage: async (_,message) => {
      if(message.action==='ok-filing-opened'){assert.equal(_,42);announced=true;return;}
      if(message.action==='ok-detail-stage'){assert.equal(_,42);assert.equal(message.filing,id);return;}
      if (selected) {
        if (mode==='late-detail' && clock-seenAt<6500) return {};
        if (mode==='ywca-detail' && clock-seenAt<19600) return {verification:true};
        if (mode==='unreadable-detail') return {};
        if(mode==='late-blocked') return {verification:true};
        if (mode==='detail' && clock-seenAt<14500) return {verification:true};
        return {result:{identifier:id,name:org.name}};
      }
      if (message.command==='submit') {assert.equal(message.term,org.name); submitted++; seenAt=clock; return {phase:'dispatched'};}
      if(message.command==='retry-rejected'){
        if(mode==='form-changed') return {phase:'waiting'};
        assert.ok(['late-ready','late-resubmit','brief-refusal'].includes(mode));
        if(mode==='brief-refusal')assert.equal(message.requireRefusal,true);
        assert.equal(message.term,org.name);
        assert.equal(submitted,1);
        assert.equal(clock,mode==='brief-refusal'?800:mode==='late-resubmit'?24400:14400);
        submitted++;
        return {phase:'dispatched'};
      }
      assert.equal(message.command,'inspect');
      if (mode==='opening-gateway' && !reloads || mode==='persistent-gateway') return {phase:'gateway-error'};
      if (!submitted) return {phase:'name'};
      if(mode==='brief-refusal' && submitted===1)
        return clock<800?{phase:'waiting'}:{phase:'name',retryReady:true,firstDom:{notice:5,cleared:621,refused:5,cancelled:1}};
      if(mode==='ordinary-pending' && clock<1600)return {phase:'name',retryReady:false};
      if(mode==='stuck-form')return {phase:'name',retryReady:false};
      if (mode==='changed-before-notice') {assert.equal(message.term,org.name);return {phase:'changed-name'};}
      if (mode==='late-resubmit') {
        if (clock<24400) return {phase:'verification',rejected:true};
        if (submitted===1) return {phase:'name'};
        if (clock<27800) return {phase:'waiting'};
      }
      if (mode==='persistent-notice' || (['late-ready','automatic-grid','form-changed'].includes(mode) && clock<14400))
        return {phase:'verification',rejected:true};
      if (mode==='late-ready' && submitted===1 || mode==='form-changed' && clock===14400) return {phase:'name'};
      if (['navigation-handoff','late-detail','late-blocked','ywca-detail','unreadable-detail'].includes(mode) && clock<20800) return {phase:'waiting'};
      if (mode==='edge-grid' && clock<24950)return {phase:'verification',rejected:false};
      if (mode==='blocked' || (mode==='results' && clock-seenAt<6000)) return {phase:'verification',rejected:false};
      return {phase:'rows',rows:[{id,name:org.name}]};
    }
  };
  const chrome={tabs, runtime:{id:'test',onMessage:{addListener:fn=>{listener=fn;}}},
    storage:{session:{get:async()=>({}),remove:async()=>{}}}};
  vm.runInNewContext(script,{chrome,URL,Date:{now:()=>clock},
    setTimeout:fn=>{clock+=200;queueMicrotask(fn);},
    captureOklahomaDetail:async (_,record)=>({result:{...record,image:'fixture'}})});
  const result=await new Promise(resolve=>listener({action:'ok-first-pass',command:'start',id:'a'.repeat(36),name:submittedName,terms:[org.name]},
    {id:'test',frameId:0,url:origin,tab:{id:42,windowId:2}},resolve));
  assert.equal(submitted,mode==='persistent-gateway'?0:['late-ready','late-resubmit','brief-refusal'].includes(mode)?2:1);
  assert.equal(reloads,['opening-gateway','persistent-gateway'].includes(mode)?1:0);
  assert.equal(closed,1);
  assert.ok(clock <= 52000);
  if(mode==='edge-grid'||mode==='blocked'){
    assert.equal(clock,25000);
    assert.equal(result.firstSearch.clicked,0);
    assert.equal(result.firstSearch.notice,0);
    assert.equal(result.firstSearch.last,25000);
    assert.equal(result.firstSearch.read,mode==='edge-grid'?25000:undefined);
  }
  if(mode==='navigation-handoff')assert.equal(clock,36000);
  const expectedTime = {ordinary:0, results:6000, detail:14600, 'detail-loading':0, 'late-ready':14400, 'automatic-grid':14400, 'late-detail':27400, 'ywca-detail':40400, 'late-resubmit':27800};
  if (Object.hasOwn(expectedTime,mode)) assert.equal(clock,expectedTime[mode]);
  if(mode==='suffix' && (org.name.toLowerCase().match(/[a-z0-9]+/g)||[]).length<2){
    assert.equal(result.phase,'complete');
    assert.equal(result.receipts[0].phase,'rows');
    assert.equal(result.receipts[0].rows.length,1);
  }else if(mode==='stuck-form'){
    assert.equal(result.phase,'form-no-result');assert.equal(result.clicks,1);assert.equal(clock,25000);
  }else if(mode==='persistent-gateway'){
    assert.match(result.error,/search form/);
    assert.equal(clock,25000);
  }else if(mode==='changed-before-notice'){
    assert.match(result.error,/original search/);assert.equal(clock,0);
  }else if(mode==='unreadable-detail'){
    assert.match(result.error,/did not finish loading/);
    assert.equal(clock,28000);
  }else if(mode==='late-blocked'){
    assert.equal(result.phase,'source-unavailable');
    assert.equal(result.at,'filing detail');
    assert.equal(result.progress.completed[0].term,org.name);
    assert.equal(result.progress.completed[0].count,1);
    assert.equal(result.progress.completed[0].elapsedMs,20800);
    assert.equal(result.progress.filing,id);
    assert.equal(clock,42800);
    assert.equal(result.detail,undefined);
  }else if(['blocked','persistent-notice'].includes(mode)){
    assert.equal(result.phase,'source-unavailable');
    assert.equal(result.at,'search results');
    assert.equal(result.progress.term,org.name);
    assert.equal(result.progress.submitted,true);
    assert.equal(result.progress.completed.length,0);
    assert.equal(result.progress.elapsedMs,25000);
    assert.equal(clock,25000);
    assert.equal(result.requestId,undefined);
  }else{
    assert.equal(result.phase,'detail');
    assert.equal(result.detail.identifier,id);
    assert.equal(result.detail.name,org.name);
    assert.equal(result.receipts.length,1);
  }
}
test('Oklahoma waits on the same page for delayed results and detail, then closes any unresolved check',async()=>{
  assert.equal(new Set(roster.map(x=>x.ein)).size,roster.length);
  for(const org of roster){
    for(const mode of ['ordinary','results','detail','blocked','late-detail','detail-loading','late-blocked','late-ready','automatic-grid','persistent-notice','form-changed','ywca-detail','late-resubmit','unreadable-detail','changed-before-notice']) await run(org,mode);
  }
  console.log(roster.length+' distinct organizations, fifteen timing conditions each');
});

test('read a first result that becomes visible in the last polling interval',async()=>{
  for(const org of roster)await run(org,'edge-grid');
});

test('export only bounded first-search timing, independently of filing decisions',async()=>{
  const source=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  const origin='https://charityclarity-final-four-29-2.onrender.com';
  for(const outcome of ['complete','source-unavailable']){
    let receive;
    const firstSearch={clicked:1000,attached:1001,notice:1100,ignored:'unexpected',last:25999,
      ...(outcome==='complete'?{cleared:25800,visible:25950,read:25997,lastPhase:'rows'}:{lastPhase:'verification'})};
    const window={addEventListener:(_,fn)=>{receive=fn;},removeEventListener(){},postMessage(m){
      receive({source:window,origin,data:{callId:m.callId,channel:'cc-ok-first-response',
        response:{phase:outcome,firstSearch,at:'search results'}}});
    }};
    const env=vm.createContext({window,location:{origin},crypto:{randomUUID:()=>'qa'},performance:{now:()=>0},setTimeout,clearTimeout});
    vm.runInContext(source,env);
    const events=[];
    const result=await env.oklahomaMessage('start',{id:'qa'},null,(stage,values)=>events.push({stage,values}));
    assert.equal(result.phase,outcome);assert.equal(result.firstSearch,undefined);
    assert.equal(events.length,1);assert.equal(events[0].stage,'Oklahoma first search observed');
    const fields=events[0].values;
    assert.equal(fields.state,'OK');assert.equal(fields.notice_ms,100);assert.equal(fields.ignored,undefined);
    assert.equal(fields.visible_ms,outcome==='complete'?24950:undefined);
    assert.equal(fields.read_ms,outcome==='complete'?24997:undefined);
  }
});

test('act once on verified first-click rejection, keep waiting on an accepted form',async()=>{
  for(const org of roster)for(const mode of ['brief-refusal','ordinary-pending','stuck-form'])await run(org,mode);
});

test('refresh an initial gateway failure only once within the original deadline',async()=>{
  for(const org of roster){
    await run(org,'opening-gateway');
    await run(org,'persistent-gateway');
  }
});

test('announce the matched filing before waiting for detail navigation',async()=>{
  for(const org of roster)await run(org,'navigation-handoff');
});

test('an Oklahoma deadline keeps the last filing stage and a user stop stays a cancellation',async()=>{
  const ui=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  const origin='https://charityclarity-final-four-29-2.onrender.com';
  for(const org of roster)for(const stage of ['search','navigation','reading','capture','user-stop']){
    let receive,expire,clock=0,cancelled=0;
    const controller=new AbortController();
    const filing=org.ein.replace(/\D/g,'');
    const window={addEventListener:(_,f)=>{receive=f;},removeEventListener:()=>{},postMessage(m){
      if(m.command==='cancel'){cancelled++;return;}
      const emit=(channel,extra={})=>receive({source:window,origin,data:{channel,callId:m.callId,filing,...extra}});
      clock=20000;
      if(stage!=='search')emit('cc-ok-filing-opened');
      if(stage==='reading'||stage==='capture')emit('cc-ok-detail-stage',{stage:'reading'});
      if(stage==='capture')emit('cc-ok-detail-stage',{stage:'capture'});
      emit('cc-ok-detail-stage',{filing:'different',stage:'capture'});
      if(stage==='user-stop')controller.abort();else expire();
    }};
    const env=vm.createContext({window,location:{origin},crypto:{randomUUID:()=>'request'},performance:{now:()=>clock},
      clearTimeout:()=>{},setTimeout:(fn,ms)=>{expire=fn;assert.ok(clock+ms<=60000);return 1;},AbortSignal,
      fetch:async(_,opts)=>{assert.equal(JSON.parse(opts.body).action,'ok-first-start');return {ok:true,json:async()=>({id:'test',terms:[org.name]})};}});
    vm.runInContext(ui,env);
    const pending=env.oklahomaLookup({apiBase:'',name:org.name,ein:org.ein,aliases:[],credentials:{},signal:controller.signal});
    if(stage==='user-stop')await assert.rejects(pending,/stopped/);
    else{
      const result=await pending;
      assert.equal(result.reason_code,'OK_CONNECTOR_DEADLINE');
      assert.equal(result.success,false);
      assert.equal(result.evidence_url,undefined);
      if(stage!=='search'){
        assert.ok(result.source_url.endsWith('id='+filing));
        assert.ok(result.comments.includes({navigation:'page was opening',reading:'waiting for its filing details',capture:'capturing the verified filing details'}[stage]));
      }else assert.ok(result.source_url.endsWith('charityInquiryFind.aspx'));
    }
    assert.equal(cancelled,1);
  }
});

test('a filing-name suffix difference still binds the detail to the actual returned name',async()=>{
  for(const org of roster){
    const name=org.name.replace(/[,\s]+(?:inc\.?|incorporated)$/i,'').trim();
    await run({...org,name},'suffix');
  }
  await run({name:'YWCA USA',ein:'13-1624103'},'suffix');
});

test('already-loaded connectors finish from the same search, or release it without a verification prompt',async()=>{
  const ui=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  for(const org of roster){
    for(const finishes of [true,false]){
      const commands=[];
      let finishesPosted=0;
      const env=vm.createContext({AbortSignal,performance:{now:()=>commands.length?10000:0},
        fetch:async (_url,opts)=>{
          const data=JSON.parse(opts.body);
          let value={id:'request',terms:[org.name],token:'signed'};
          if(data.action==='ok-first-finish'){
            finishesPosted++;
            value={state:'OK',ein:org.ein,status:'Current',success:true,evidence_url:'fixture.pdf'};
          }
          return {ok:true,json:async()=>value};
        }});
      vm.runInContext(ui,env);
      env.oklahomaMessage=async(command,request)=>{
        assert.equal(request.id,'request');commands.push(command);
        return command==='resume' && finishes?{phase:'detail'}:{phase:'verification'};
      };
      const result=await env.oklahomaLookup({apiBase:'',credentials:{},name:org.name,ein:org.ein,aliases:[]});
      assert.deepEqual(commands,finishes?['start','resume']:['start','resume','cancel']);
      assert.equal(finishesPosted,Number(finishes));
      assert.equal(result.status,finishes?'Current':'Site Not Reachable');
      assert.equal(result.ok_first_pass,undefined);
      const display=vm.createContext({window:{}});
      vm.runInContext(fs.readFileSync(path.join(__dirname,'../web-staging/identity-review.js'),'utf8'),display);
      assert.equal(display.window.CCIdentityReview.statusLabel(result),result.status);
      assert.equal(display.window.CCIdentityReview.reviewHandoff(result),'');
    }
  }
});

test('only the first selected-filing signal for this call can extend its watchdog', async () => {
  const ui=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  const origin='https://charityclarity-final-four-29-2.onrender.com';
  for(const command of ['start','cancel','open','resume']){
    let receive,clock=0;
    const timers=[];
    const window={
      addEventListener:(_,fn)=>{receive=fn;},removeEventListener:()=>{},
      postMessage(message){
        const send=(channel,callId)=>receive({source:window,origin,data:{channel,callId,response:{phase:'complete'}}});
        clock=24000;
        send('cc-ok-filing-opened','different-call');
        assert.deepEqual(timers,[35000]);
        send('cc-ok-filing-opened',message.callId);
        clock=28000;
        send('cc-ok-filing-opened',message.callId);
        send('cc-ok-first-response',message.callId);
      }
    };
    const env=vm.createContext({window,location:{origin},performance:{now:()=>clock},
      crypto:{randomUUID:()=>'message-id'},setTimeout:(_,ms)=>{timers.push(ms);return 1;},clearTimeout:()=>{}});
    vm.runInContext(ui,env);
    const result=await env.oklahomaMessage(command,{id:'run-id'});
    assert.equal(result.phase,'complete');
    assert.deepEqual(timers,command==='start'?[35000,30000]:[35000]);
  }
});

test('classify only Oklahoma search deadlines as unavailable at the connector boundary',async()=>{
  const ui=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  const display=vm.createContext({window:{}});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../web-staging/identity-review.js'),'utf8'),display);
  for(const org of roster){
    for(const [error,unavailable] of [
      ...['search form','name form','search results'].map(stage=>[
        'Oklahoma did not finish loading the '+stage+' within the lookup deadline.',true]),
      ['Oklahoma did not finish loading the filing 123456789 within the lookup deadline.',false],
      ['Oklahoma returned competing records with the same name. Confirm the filing identity.',false],
      ['Oklahoma returned an unreadable result grid.',false],
      ['No Oklahoma connector response.',false]
    ]){
      let receive,starts=0;
      const origin='https://charityclarity-final-four-29-2.onrender.com';
      const window={
        addEventListener:(_,fn)=>{receive=fn;},removeEventListener:()=>{},
        postMessage(message){
          assert.equal(message.command,'start');starts++;
          receive({source:window,origin,data:{callId:message.callId,channel:'cc-ok-first-response',response:{error}}});
        }
      };
      const env=vm.createContext({window,location:{origin},performance:{now:()=>0},AbortSignal,
        crypto:{randomUUID:()=>'fixture'},setTimeout,clearTimeout,fetch:async(_,opts)=>{
          assert.equal(JSON.parse(opts.body).action,'ok-first-start');
          return {ok:true,json:async()=>({terms:[org.name],id:'case'})};
        }});
      vm.runInContext(ui,env);
      const result=await env.oklahomaLookup({apiBase:'',credentials:{},name:org.name,ein:org.ein,aliases:[]});
      assert.equal(starts,unavailable?2:1); // Search deadlines get one bounded inline retry.
      assert.equal(result.reason_code,unavailable?'OK_SEARCH_DEADLINE':'OK_SOURCE_INCOMPLETE');
      assert.equal(display.window.CCIdentityReview.statusLabel(result),unavailable?'Site Not Reachable':'Review required');
      assert.equal(result.success,false);
      assert.ok(result.comments.includes(error));
      assert.equal(result.evidence_url,undefined);
    }
  }
});

test('a later interrupted term retains prior page counts in the result without finalizing a negative',async()=>{
  const ui=fs.readFileSync(path.join(__dirname,'../deployment/ok-first-pass-ui.js'),'utf8');
  for(const org of roster){
    const terms=[org.name,org.name+' Foundation'];
    const env=vm.createContext({AbortSignal,performance:{now:()=>0},fetch:async(_,options)=>{
      assert.equal(JSON.parse(options.body).action,'ok-first-start');
      return {ok:true,json:async()=>({id:'case',terms})};
    }});
    vm.runInContext(ui,env);
    env.oklahomaMessage=async()=>({phase:'source-unavailable',at:'search results',progress:{
      completed:[{term:terms[0],count:15,elapsedMs:8200}],term:terms[1],submitted:true
    }});
    const result=await env.oklahomaLookup({apiBase:'',credentials:{},name:org.name,ein:org.ein,aliases:[]});
    assert.equal(result.status,'Site Not Reachable');
    assert.ok(result.comments.includes(terms[0]+' (15 rows, 8.2s)'));
    assert.ok(result.comments.includes('Aurora clicked Search for “'+terms[1]+'”. No result page was confirmed for that term.'));
    assert.equal(result.evidence_url,undefined);
  }
});

test('two completed pages allow only the submitted third query a bounded response window',async()=>{
  for(const org of roster){
    for(const [arrival,noticeClears] of [[24000,null],[31000,null],[Infinity,null],
                                          [31000,28000],[Infinity,Infinity],[Infinity,28000]]){
      let retryClicks=0;
      let clock=0,listener,submitted=false,clicks=0,url='';
      const terms=[org.name,org.name+' short',org.name+' keyword'];
      const tabs={
        create:async info=>{url=info.url;return {id:9};},get:async()=>({id:9,url,status:'complete'}),
        update:async()=>{submitted=false;},remove:async()=>{},
        sendMessage:async(id,msg)=>{
          if(msg.command==='submit'){assert.equal(msg.term,terms[clicks++]);submitted=true;return {phase:'dispatched'};}
          if(msg.command==='retry-rejected'){
            assert.equal(clicks,3);assert.ok(clock>=noticeClears);assert.equal(retryClicks++,0);
            return {phase:'dispatched'};
          }
          assert.equal(msg.command,'inspect');
          if(!submitted)return {phase:'name'};
          if(clicks===3 && noticeClears!==null && !retryClicks){
            return clock<noticeClears?{phase:'verification',rejected:true}:{phase:'name'};
          }
          if(clock<[10600,21400,arrival][clicks-1])return {phase:'waiting'};
          return {phase:'rows',rows:[{id:'789',name:'Unrelated Record'}]};
        }
      };
      const chrome={tabs,runtime:{id:'test',onMessage:{addListener:f=>{listener=f;}}},storage:{session:{get:async()=>({}),remove:async()=>{}}}};
      vm.runInNewContext(script,{chrome,URL,Date:{now:()=>clock},setTimeout:f=>{clock+=200;queueMicrotask(f);}});
      const result=await new Promise(done=>listener({action:'ok-first-pass',command:'start',id:'a'.repeat(36),name:org.name,terms},
        {id:'test',frameId:0,url:'https://charityclarity-final-four-29-2.onrender.com',tab:{id:42,windowId:2}},done));
      assert.equal(clicks,3);
      assert.equal(result.firstSearch.following.length,2);
      assert.equal(result.firstSearch.following[0].clicks,1);
      assert.equal(result.firstSearch.following[1].clicks,noticeClears===28000?2:1);
      assert.ok(result.firstSearch.following[1].opened>=result.firstSearch.following[0].opened);
      assert.equal(retryClicks,noticeClears===28000?1:0);
      if(noticeClears===Infinity){
        assert.equal(result.phase,'source-unavailable');assert.equal(result.progress.completed.length,2);assert.equal(clock,32400);
      }else if(Number.isFinite(arrival)){
        assert.equal(result.phase,'complete');assert.equal(result.receipts.length,3);assert.equal(clock,arrival);
      }else{
        assert.ok(result.error);assert.equal(clock,32400);
      }
    }
  }
});
