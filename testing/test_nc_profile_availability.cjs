const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const roster=JSON.parse(fs.readFileSync(process.env.CC_NC_ROSTER500,'utf8'));
assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
class El{constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.handlers={};this.dataset={};this.textContent='';}appendChild(e){this.children.push(e);return e;}setAttribute(k,v){this.attributes[k]=v;}addEventListener(k,v){this.handlers[k]=v;}}
const walk=e=>[e,...e.children.flatMap(walk)],window={};
vm.runInNewContext(fs.readFileSync(process.env.CC_PROFILE_UI_SOURCE||'web-staging/identity-review.js','utf8'),{window,URL,document:{createElement:t=>new El(t)}});
const pdf='/state-snapshots/'+'a'.repeat(64)+'.pdf',base='https://www.sosnc.gov/online_services/search/charities_profile/';
function fixture(org,state='NC'){
 const candidates=[1,2,3].map(n=>({id:String(n),name:org.name,identifier:'NCAPP-'+n,source_url:base+n,raw_status:'In-Process',...(n<3?{evidence_url:pdf}:{} )}));
 return {state,ein:org.ein,status:'Unable to Confirm',success:false,nc_incomplete_source:{schema:1,displayed_total:2,returned_cards:3,profile_checks:candidates.map((r,i)=>({identifier:r.identifier,source_url:r.source_url,status:i<2?'read':'unavailable',reason:i<2?'':'source_error',snapshot_available:i<2}))},identity_review:{exclusive:true,search_complete:false,candidates}};
}
function render(row){const root=new El('td');window.CCIdentityReview.render(root,row,async()=>{},async()=>{});return root;}
test('500 synthetic NC inputs: plain incomplete-source notice and bound failed-profile explanation retain working originals and controls',()=>{
 for(const org of roster){const row=fixture(org),root=render(row),nodes=walk(root);
  assert(nodes.some(e=>e.textContent==='Not all North Carolina results could be verified. Review the available records below.'));
  assert(!nodes.some(e=>String(e.textContent).includes('reports 2 results')||String(e.textContent).includes('result count')));
  const cards=nodes.filter(e=>e.tag==='div'&&String(e.className).includes('rounded-md'));
  assert.equal(cards.length,3);assert.equal(cards.filter(e=>walk(e).some(x=>String(x.textContent).startsWith('Profile unavailable:'))).length,1);
  assert(walk(cards[2]).some(e=>e.textContent.includes('Only the search-result card was readable')));
  for(const c of cards){assert(walk(c).some(e=>e.tag==='button'&&e.textContent==='Confirm this record'&&!e.disabled));assert(walk(c).some(e=>e.tag==='button'&&e.textContent==='Reject match'&&!e.disabled));}
  for(const c of cards.slice(0,2))assert(walk(c).some(e=>e.tag==='a'&&e.textContent==='View State Snapshot (PDF)'));
  for(const state of ['OK','GA','NV','AL','NY','DC','MS'])assert(!walk(render(fixture(org,state))).some(e=>String(e.textContent).includes('Profile unavailable:')||String(e.textContent).startsWith('Not all North Carolina results')));
 }
});
test('wrong record/URL and malformed counts cannot display a failure note; missing image and unread profile stay distinct',()=>{
 for(const change of [r=>r.nc_incomplete_source.profile_checks[2].identifier='NCAPP-99',r=>r.nc_incomplete_source.profile_checks[2].source_url=base+'99']){
  const row=fixture(roster[0]);change(row);assert(!walk(render(row)).some(e=>String(e.textContent).startsWith('Profile unavailable:')));
 }
 const row=fixture(roster[0]);row.nc_incomplete_source.displayed_total=1000;assert(!walk(render(row)).some(e=>String(e.textContent).startsWith('Not all North Carolina results')));
 row.nc_incomplete_source.profile_checks.unshift(null);assert(walk(render(row)).some(e=>String(e.textContent).startsWith('Profile unavailable:')));
 row.nc_incomplete_source.profile_checks[2]={...row.nc_incomplete_source.profile_checks[2],status:'not_read'};assert(walk(render(row)).some(e=>String(e.textContent).startsWith('This profile was not read')));
 row.nc_incomplete_source.profile_checks[2]={...row.nc_incomplete_source.profile_checks[2],status:'read',snapshot_available:false};assert(walk(render(row)).some(e=>String(e.textContent).startsWith('Profile read successfully;')));
});
