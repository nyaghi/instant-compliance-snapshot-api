const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const content=fs.readFileSync('deployment/staging_connector/registry-content.js','utf8');
const worker=fs.readFileSync('deployment/staging_connector/registry-worker.js','utf8');
const parser=content.slice(content.indexOf('  function nmSearchPage('),content.indexOf('  async function handle('));
const collect=worker.slice(worker.indexOf('async function registryNmCollectPages('),worker.indexOf('async function performRegistryQuery('));
const source=JSON.parse(fs.readFileSync('testing/fixtures/nm-paginated-grid-20261218.json','utf8'));
function fixture(pages=source.pages,opts={}){
 let page=1;const q={state:'NM',operation:'search',name:source.name,ein:'208084828'},calls=[];
 const job={closed:false,activeExpiresAt:Date.now()+30000};
 const context=vm.createContext({URL,JSON,Date,Set,Number,Math,Error,location:{origin:'https://secure.nmdoj.gov'},documentId:'doc1',text:e=>e?.innerText||'',document:{querySelector(selector){
  if(selector.endsWith('GridView1'))return {querySelectorAll(s){
   if(s==='table span')return [{innerText:String(opts.stalePage?1:page)},{innerText:'20005'},{innerText:'21128'}];
   if(s==='a')return [{getAttribute:()=>"javascript:__doPostBack('ctl00$MainContent$GridView1','Page$"+(page===1?2:1)+"')",closest:()=>({querySelectorAll:()=>[{innerText:String(opts.stalePage?1:page)}]})}];
   return pages[page-1].map(r=>({innerText:r.text,href:r.href}));
  }};
  if(selector.endsWith('LabelRecCount'))return {innerText:'Charities Found: '+(opts.total??pages.flat().length)};
  if(selector.endsWith('DropDownListPageSize'))return {value:'1000'};
  return {value:selector.endsWith('CharityName')?(opts.wrongQuery?'changed':q.name):''};
 }},registryMessage:async(_,m)=>{
  calls.push(m.action);
  if(m.action==='registry-nm-next'){
   assert.equal(m.page,page+1);assert.equal(m.document,'doc'+page);
   if(opts.failNext)throw Error('blocked');
   const old=page;page++;context.documentId='doc'+page;return {ok:true,documentId:'doc'+old};
  }
  const v=context.nmSearchPage(q);if(opts.wrongBinding)v.evidence.query={...q,name:'other'};return v;
 },registryReady:async(_,old,path,budget)=>{assert.ok(budget>0&&budget<=30000);assert.equal(path,'/CharitySearch/');if(opts.failReady)throw Error('timeout');}});
 vm.runInContext(parser+collect,context);return {q,context,job,calls};
}
test('actual1346 public rows require both pages; baseline1000 guard rejects them',async()=>{
 const h=fixture(),first=h.context.nmSearchPage(h.q);assert.equal(first.evidence.complete,false);assert.equal(first.evidence.rows.length,1000);assert.notEqual(first.evidence.rows.length,first.evidence.total);
 const out=await h.context.registryNmCollectPages(h.job,h.q);assert.equal(out.evidence.complete,true);assert.equal(out.evidence.rows.length,1346);assert.equal(new Set(out.evidence.rows.map(r=>r.ein)).size,1346);assert.deepEqual(h.calls,['registry-nm-rows','registry-nm-next','registry-nm-rows']);
});
for(const [name,opts]of Object.entries({stalePage:{stalePage:true},changedQuery:{wrongQuery:true},changedBinding:{wrongBinding:true},changedTotal:{total:1347},blockedNext:{failNext:true},timeout:{failReady:true},overBound:{total:5001}}))
 test(name+' cannot produce completed evidence',async()=>{const h=fixture(undefined,opts);await assert.rejects(h.context.registryNmCollectPages(h.job,h.q));});
test('duplicate EIN across pages is rejected',async()=>{const p=structuredClone(source.pages);p[1][0]=p[0][0];const h=fixture(p);await assert.rejects(h.context.registryNmCollectPages(h.job,h.q));});
test('expired and canceled jobs never collect',async()=>{for(const opt of ['closed','expired']){const h=fixture();if(opt==='closed')h.job.closed=true;else h.job.activeExpiresAt=Date.now()-1;await assert.rejects(h.context.registryNmCollectPages(h.job,h.q));assert.equal(h.calls.length,0);}});
test('500 distinct organizations retain page2 positive and wrong-entity controls',async()=>{
 const roster=JSON.parse(fs.readFileSync(process.env.CC_INSTALLED_ROSTER500,'utf8'));assert.equal(new Set(roster.map(r=>r.ein)).size,500);
 for(const org of roster){
  const p=structuredClone(source.pages),ein=org.ein.replace(/\D/g,'');
  // Model a target only on page2; retain1000 unrelated rows on page1.
  const clean=p.map(rows=>rows.filter(r=>!r.href.includes('FEIN='+ein.slice(0,2)+'-'+ein.slice(2))));
  const all=clean.flat().slice(0,1000);all.push({text:org.name+' ('+ein.slice(0,2)+'-'+ein.slice(2)+')',href:'https://secure.nmdoj.gov/CharitySearch/CharityDetail.aspx?FEIN='+ein.slice(0,2)+'-'+ein.slice(2)});
  const h=fixture([all.slice(0,1000),all.slice(1000)]),out=await h.context.registryNmCollectPages(h.job,h.q);
  assert.equal(out.evidence.rows.filter(r=>r.ein===ein).length,1);assert.equal(out.evidence.rows.at(-1).name,org.name);assert.equal(out.evidence.total,1001);
 }
});

test('staging DOM exposes the installed connector version for reload verification',async()=>{
 const document={documentElement:{dataset:{}}},window={addEventListener:()=>{}};window.top=window;
 const context=vm.createContext({document,window,location:{origin:'https://charityclarity-final-four-29-2.onrender.com'},Set,chrome:{runtime:{getManifest:()=>({version:'0.6.140'}),sendMessage:async()=>({ok:true,capability:'dc-boss-discovery-v1',panel_reader:'selected-licensing-panel-v6'})}}});
 vm.runInContext(fs.readFileSync('deployment/staging_connector/desktop-source-bridge.js','utf8'),context);await new Promise(resolve=>setImmediate(resolve));
 assert.equal(document.documentElement.dataset.ccRegistryConnectorVersion,'0.6.140');assert.equal(document.documentElement.dataset.ccDcBossLegacyPermitNumbers,'1');
});
