const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'),
  cp=require('node:child_process'), path=require('node:path');
const root=path.resolve(__dirname,'..'), rows=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
assert.equal(rows.length,500);assert.equal(new Set(rows.map(r=>r.ein)).size,500);
class Element{constructor(tag){this.tag=tag;this.children=[];this.dataset={};}
 appendChild(e){this.children.push(e);}setAttribute(k,v){this[k]=v;}addEventListener(){}}
function load(source){const window={};vm.runInNewContext(source,{window,document:{createElement:t=>new Element(t)},URL});return window.CCIdentityReview;}
const old=load(cp.execFileSync('git',['show','33f1c86:web-staging/identity-review.js'],{cwd:root,encoding:'utf8',maxBuffer:1000000})),
 now=load(fs.readFileSync(path.join(root,'web-staging/identity-review.js'),'utf8'));
const walk=n=>[n,...n.children.flatMap(walk)], render=(api,data)=>{const n=new Element('div');api.renderEvidence(n,data);return n;},
 links=n=>walk(n).filter(n=>n.tag==='a'), clone=x=>JSON.parse(JSON.stringify(x));
const states=['AK','AL','AR','CA','CO','CT','DC','FL','GA','HI','IL','KS','KY','LA','MA','MD','ME','MI','MN','MO','MS','ND','NE','NH','NJ','NM','NV','NY','OH','OK','OR','PA','RI','SC','TN','UT','VA','WA','WI','WV'];
let guards=0,other=0;
for(const row of rows){
 const source=row.accepted, before=JSON.stringify(source);
 const fixed=links(render(now,source));assert.equal(fixed.length,1);assert.equal(fixed[0].href,source.source_url);
 assert.equal(links(render(old,source)).length,0);
 const variants=[r=>r.state='GA',r=>r.success=false,r=>r.status='Needs Review',r=>r.reason_code='OTHER',
  r=>r.identity_anchor='',r=>r.nc_incomplete_source.schema=2,r=>r.nc_incomplete_source.search_complete=true,
  r=>r.identity_review.exclusive=false,r=>r.identity_review.search_complete=true,
  r=>r.matched_registry_identifier='NCAPP-99999999',r=>r.matched_registry_name='Other entity',
  r=>r.source_url+='?unsafe=1',r=>r.source_url=r.identity_review.candidates[0].source_url='https://example.com/90000001',
  r=>r.identity_review.candidates[0].decision='reject',r=>r.identity_review.candidates[1].decision='accept',
  r=>{r.matched_registry_identifier=r.identity_review.candidates[0].identifier='NCAPP-99999999';},
  r=>{delete r.matched_registry_identifier;delete r.identity_review.candidates[0].identifier;}];
 for(const change of variants){const r=clone(source);change(r);assert.equal(links(render(now,r)).filter(n=>n.textContent==='Open confirmed North Carolina record').length,0);guards++;}
 const pdf=clone(source);pdf.evidence_url='/state-snapshots/'+'a'.repeat(64)+'.pdf';
 assert.deepEqual(render(now,pdf),render(old,pdf));
 for(const state of states){const r={...source,state};assert.deepEqual(render(now,r),render(old,r));other++;}
 assert.equal(JSON.stringify(source),before);
}
if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify({passed:true,distinct_organizations:500,
 adverse_guard_cases:guards,unchanged_other_state_renderings:other,pdf_rendering_preserved:true,live_searches:0},null,2));
console.log(`500 organizations: selected source in Comments, ${guards} adverse guards, ${other} unchanged other-state renderings and PDF precedence passed.`);
