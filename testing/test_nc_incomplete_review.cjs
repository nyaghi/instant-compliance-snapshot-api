const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..'),cases=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
assert.equal(cases.length,500);assert.equal(new Set(cases.map(c=>c.ein)).size,500);
process.env.CC_TEST_TRIAL_DIR=path.join(root,'deployment/staging_connector');
// Reuse the existing fake public DOM; capture its actual message listener.
const harnessSource=fs.readFileSync(path.join(root,'testing/run_nc_public_dom.cjs'),'utf8')
 .replace('onMessage:{addListener(){}}','onMessage:{addListener(fn){this.listener=fn;}}')+'\nmodule.exports={harness};';
const moduleValue={exports:{}};
vm.runInNewContext(harnessSource,{require:n=>n==='node:test'?{test:()=>{}}:require(n),module:moduleValue,
 __dirname:path.join(root,'testing'),process,setTimeout,clearTimeout,URL});
const harness=moduleValue.exports.harness;
class Element {constructor(tag){this.tag=tag;this.children=[];this.events={};this.dataset={};this.disabled=false;}
 appendChild(e){this.children.push(e);}setAttribute(k,v){this[k]=v;}addEventListener(k,v){this.events[k]=v;}}
const window={};vm.runInNewContext(fs.readFileSync(path.join(root,'web-staging/identity-review.js'),'utf8'),
 {window,document:{createElement:tag=>new Element(tag)},URL});
const createRecovery=vm.runInNewContext(fs.readFileSync(path.join(root,'deployment/post-run-recovery.js'),'utf8')+'\ncreatePostRunRecovery',
 {AbortController,performance,setTimeout,clearTimeout});
const walk=n=>[n,...n.children.flatMap(walk)];
async function check(item,ids=['90000001','90000002','90000003']){
 const rows=ids.map(()=>({'CSL Legal Name':item.name,'CSL Type':'In-Process',Status:'In-Process',License:''}));
 const h=harness({cards:rows,total:2,query:item.name,profileIds:ids});
 const query={state:'NC',operation:'search',name:item.name};
 const response=await new Promise(resolve=>h.context.chrome.runtime.onMessage.listener(
  {action:'registry-nc-rows',query},{id:'fixture'},resolve));
 assert.equal(response.ok,false);assert.equal(response.reason,'NY_CONNECTOR_REGISTRY_NC_RESULT_COUNT_MISMATCH');
 assert.equal(response.evidence,undefined);assert.equal(response.nc_partial_candidates.complete,false);
 assert.equal(response.nc_partial_candidates.displayed_total,2);assert.equal(response.nc_partial_candidates.rows.length,3);
 assert.deepEqual(JSON.parse(JSON.stringify(response.nc_partial_candidates.query)),query);
 const candidateData=response.nc_partial_candidates.rows.map((r,i)=>({id:String(i),name:r['CSL Legal Name'],
  identifier:'NCAPP-'+ids[i],raw_status:r.Status,source_url:r.profile_url,decision:''}));
 const data={state:'NC',ein:item.ein,organization_name:item.name,status:'Unable to Confirm',success:false,
  source_note:'Confirm a record. In-Process is Pending; insufficient filing information uses a conservative Delinquent default.',
  nc_incomplete_source:{schema:1,search_complete:false},identity_review:{exclusive:true,search_complete:false,candidates:candidateData}};
 const recovery=createRecovery({lookup:()=>assert.fail('A candidate choice must not be replaced by another automatic search'),
  contains:r=>r===data,commit:()=>assert.fail(),display:()=>{},rowBusy:()=>{},observe:()=>{},
  statusLabel:window.CCIdentityReview.statusLabel,historyOnly:window.CCIdentityReview.usesSearchHistoryOnly});
 await recovery.start([data],{});
 assert.equal(window.CCIdentityReview.statusLabel(data),'Confirm match');
 const parent=new Element('div'),decisions=[];
 window.CCIdentityReview.render(parent,data,async(...args)=>decisions.push(args),async()=>{});
 const nodes=walk(parent),buttons=nodes.filter(n=>n.tag==='button'&&n.textContent==='Confirm this record');
 assert.equal(buttons.length,3);assert.equal(nodes.filter(n=>n.tag==='a'&&n.textContent==='Open North Carolina record').length,3);
 await buttons[1].events.click();assert.deepEqual(decisions,[['1','accept']]);
 const unhealthy=harness({cards:rows,total:2,query:'Different submitted name',profileIds:ids});
 await assert.rejects(unhealthy.api.ncRows(query),e=>/QUERY_CHANGED/.test(e.message)&&!e.ncPartialCandidates);
 const healthy=harness({cards:[rows[0]],total:1,query:item.name,profileIds:[ids[0]]});
 assert.equal((await healthy.api.ncRows(query)).evidence.complete,true);
 return {ein:item.ein,name:item.name,collector_keeps_count_failure:true,partial_cards:3,
  confirmation_buttons:3,healthy_source_unchanged:true,live_searches:0};
}
(async()=>{const rows=[];for(const item of cases)rows.push(await check(item));
 const actual=JSON.parse(fs.readFileSync(path.join(root,'testing/fixtures/nc-horn-incomplete-review-20261215.json'),'utf8'));
 await check({name:actual.rows[0]['CSL Legal Name'],ein:'930773613'},actual.rows.map(r=>r.profile_url.split('/').at(-1)));
 if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify({passed:true,distinct_organizations:500,
  controlled_collector_and_UI_cases:500,live_searches:0,actual_horn_fixture_passed:true,rows},null,2));
 console.log('500 distinct organizations: actual collector failure payload, query binding, three confirmation choices, healthy source and observed Horn fixture passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
