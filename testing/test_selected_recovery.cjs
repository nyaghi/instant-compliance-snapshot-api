// Run with a JSON roster of archived organizations. Timing and DOM states are modeled.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const dir = __dirname + '/../deployment/staging_connector/';
const worker = fs.readFileSync(dir+'registry-worker.js','utf8');
const content = fs.readFileSync(dir+'registry-content.js','utf8');
const main = fs.readFileSync(dir+'registry-ms-main.js','utf8');
const roster = JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
assert.equal(new Set(roster.map(r=>r.ein)).size,150);
function section(source, first, next) {
  assert.ok(source.includes(first) && source.includes(next));
  return source.slice(source.indexOf(first),source.indexOf(next,source.indexOf(first)));
}
const nc = section(worker,'async function retryNcOpeningForm','async function registryReady');
const ms = section(content,'let msDocumentRequest=null;','function ncPublishedProfileError');
const url='https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx';
async function northCarolina(org) {
  const id=Number(org.ein.replace('-',''));
  let now=20100,count=0;
  const source='https://www.sosnc.gov/online_services/search/Charities';
  const job={tab:id};
  const ctx={job,owned:new Set([id]), Date:{now:()=>now},registryStart:()=>source,diagnostic(){},
    chrome:{tabs:{get:async()=>({id,url:source}),reload:async()=>{count++;}}}};
  const retry=vm.runInNewContext(nc+';retryNcOpeningForm',ctx);
  const observed={ready:false,verification_pending:true,nc_source_observation:{source_status:403,route:'search',document_state:'complete'}};
  for(const v of [{...observed,ready:true},{...observed,verification_pending:false},{...observed,nc_source_observation:{...observed.nc_source_observation,source_status:429}}])
    assert.equal(await retry(job,v,0,45000),false);
  assert.equal(await retry(job,observed,0,24000),false);
  assert.equal(await retry(job,observed,0,45000),true);
  assert.equal(await retry(job,observed,0,45000),false);
  assert.equal(count,1);
}
async function mississippi(org,mode) {
  const query={state:'MS',operation:'detail',identifier:org.states.MS.identifier||org.ein.replace('-','')};
  const name=org.states.MS.name||org.name,doc=new EventTarget(),win=new EventTarget();
  let clock=0,clicks=0,panelVisible=false,timer,cleared=false,xhr;
  class DetailEvent extends Event {constructor(n,o){super(n);this.detail=o.detail;}}
  class Xhr extends EventTarget {open(){}send(){}}
  const detail=url.replace('Portal.aspx','~/ViewXSLTFileByName.aspx?providerName=CH_EntityBasedFilingDetails&FilingId=1');
  const link={isConnected:true,click(){
    clicks++;xhr=new Xhr();xhr.open('GET',detail);xhr.send();
    if(mode!=='pending')xhr.dispatchEvent(new Event('loadend'));
    panelVisible=mode==='healthy'||mode==='mismatch'||(mode==='recover'&&clicks===2);
  }};
  const cells=[{}, {innerText:query.identifier}];
  const row={cells,querySelector:sel=>sel.startsWith('a.')?link:cells[1]};
  const panel={querySelector:()=>({innerText:mode==='mismatch'?'Wrong organization':name}),querySelectorAll:()=>[['Filing Number',query.identifier],['Filing Status','Exempt']].map(([k,v])=>({querySelector:()=>({innerText:k}),cells:[{}, {innerText:v}]}))};
  Object.assign(doc,{querySelectorAll:()=>[row],querySelector:sel=>sel==='#printDiv1'&&panelVisible?panel:null});
  Object.assign(win,{top:win,postMessage(){}});
  const ctx={Event,CustomEvent:DetailEvent,URL,window:win,document:doc,location:new URL(url),XMLHttpRequest:Xhr,Date:{now:()=>clock},performance:{now:()=>clock},text:el=>el?.innerText||'',visible:el=>!!el,
    msSignal:'test',msLastDiagnostic:{},msLastPages:new Map([[query.identifier,1]]),msLastRows:[{identifier:query.identifier,name}],msLastQuery:org.name,
    PerformanceObserver:class{observe(){}disconnect(){}},wfcAwait:(_,f)=>f(),setTimeout:(f,ms)=>{timer={f,ms};return 1;},clearTimeout:()=>{cleared=true;},
    wait:async(fn,ms,{action})=>{action();let val=fn();if(val)return val;clock=timer.ms;
      if(mode==='expired')clock=20001;
      timer.f();val=fn();if(!val)throw Error('REGISTRY_RESPONSE_INCOMPLETE');return val;}};
  vm.runInNewContext(main,ctx);
  const select=vm.runInNewContext(ms+';msDetail',ctx);
  if(mode==='recover'||mode==='healthy')assert.equal((await select(query,20000)).fields.Name,name);
  else await assert.rejects(select(query,20000));
  assert.equal(clicks,['recover','persistent'].includes(mode)?2:1);
  assert.ok(cleared);
}
(async()=>{for(const org of roster){await northCarolina(org);for(const mode of ['healthy','recover','pending','persistent','expired','mismatch'])await mississippi(org,mode);}
console.log('150 distinct NC and MS organizations passed; six MS scenarios per organization.');})().catch(e=>{console.error(e);process.exitCode=1;});
