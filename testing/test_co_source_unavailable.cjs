const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),{test}=require('node:test');
const source=JSON.parse(fs.readFileSync('testing/fixtures/co-source-unavailable-20261229/cases.json','utf8'));
function load(script){const c={window:{},TextEncoder,Blob,URL,location:{origin:'https://staging.example'}};vm.runInNewContext(script,c);vm.runInNewContext(fs.readFileSync('web-staging/excel-export.js','utf8'),c);return c;}
const candidate=load(fs.readFileSync('web-staging/identity-review.js','utf8'));
test('three real Colorado source failures retain backend unavailable label and useful source account',()=>{
 assert.equal(new Set(source.cases.map(x=>x.ein)).size,3);
 for(const {row}of source.cases){assert.equal(candidate.window.CCIdentityReview.statusLabel(row),'Site Not Reachable');assert.ok(candidate.window.CCIdentityReview.reviewHandoff(row).includes(row.source_note));assert.ok(!row.identity_review);}
});
test('identity ambiguity and candidate confirmation keep their existing controls',()=>{
 const r={...source.cases[0].row,status:'Unable to Confirm'};assert.equal(candidate.window.CCIdentityReview.statusLabel(r),'Review required');
 const pending={...source.cases[0].row,identity_review:{candidates:[{name:'Synthetic confirmation boundary control',identifier:'offline',decision:null}]}};assert.equal(candidate.window.CCIdentityReview.statusLabel(pending),'Confirm match');
});
test('source-unavailable export preserves actual label and original source explanation',async()=>{
 const buffer=Buffer.from(await candidate.window.CCExcelExport.build(source.cases.map(x=>x.row)).arrayBuffer());let at=0,xml='';
 while(buffer.readUInt32LE(at)===0x04034b50){const size=buffer.readUInt32LE(at+18),n=buffer.readUInt16LE(at+26),extra=buffer.readUInt16LE(at+28),name=buffer.subarray(at+30,at+30+n).toString(),start=at+30+n+extra;if(name==='xl/worksheets/sheet1.xml')xml=buffer.subarray(start,start+size).toString();at=start+size;}
 const decoded=xml.replace(/&quot;/g,'"').replace(/&apos;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
 assert.equal((xml.match(/Site Not Reachable/g)||[]).length,3);for(const {row}of source.cases)assert.ok(decoded.includes(row.source_note));
});
if(process.env.CC_CO_PRIOR_UI){
 const prior=load(fs.readFileSync(process.env.CC_CO_PRIOR_UI,'utf8'));
 test('exact prior script reproduced each observed wrong display label',()=>{for(const {row,prior_displayed_label}of source.cases)assert.equal(prior.window.CCIdentityReview.statusLabel(row),prior_displayed_label);});
 if(process.env.CC_CO_OFFSTATE_RESULTS)test('all37 other-state results retain prior labels and handoffs',()=>{
  const rows=Object.values(JSON.parse(fs.readFileSync(process.env.CC_CO_OFFSTATE_RESULTS,'utf8')).final).filter(r=>r.state!=='CO');assert.equal(rows.length,37);
  for(const row of rows){assert.equal(candidate.window.CCIdentityReview.statusLabel(row),prior.window.CCIdentityReview.statusLabel(row));assert.equal(candidate.window.CCIdentityReview.reviewHandoff(row),prior.window.CCIdentityReview.reviewHandoff(row));}
 });
}
