const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const reader=require('../deployment/staging_connector/dc-boss-discovery.js');
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/dc-boss-discovery-source.json','utf8'));
test('500 distinct mixed licensing responses retain short legacy and alphanumeric permits',()=>{
 const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_MIXED_ROSTER500,'utf8'));
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const org of roster){
  const body=structuredClone(fixture.search);body.data.licensingResults[0].licenseeName=org.name;
  for(const number of ['VEB-03486','23CAP-00000029','VSP-01747','1','12','123','8915']){
   const row=structuredClone(body.data.licensingResults[0]);row.licenseeName='Unrelated Vendor Example';
   row.licenseNumber=number;row.licenseActivity='Street Vending Business';row.licenseMultipleActivties=null;
   body.data.licensingResults.push(row);
  }
  assert.equal(reader.publicRows(body).length,8);
  for(const number of ['', '-----','NO-DIGITS','a2345','VEB--03486','VEB-03486\n','X'.repeat(33),'<12345>','12345678901234567',' 8915','89.15']){
   const bad=structuredClone(body);bad.data.licensingResults[1].licenseNumber=number;
   assert.throws(()=>reader.publicRows(bad),/source_row_invalid/);
  }
 }
});
test('the reported fifty visible USO rows remain available for complete grid comparison',()=>{
 const actual=JSON.parse(fs.readFileSync('testing/fixtures/dc-uso-mixed-grid-20261218.json','utf8'));
 const body=structuredClone(fixture.search);
 body.data.licensingResults=actual.rows.map((item,i)=>({...structuredClone(fixture.search.data.licensingResults[0]),
  licenseeName:item.name,licenseNumber:item.identifier,licenseActivity:item.activity,licenseMultipleActivties:null,
  licenseId:`11111111-1111-1111-1111-${String(i).padStart(12,'0')}`}));
 const rows=reader.publicRows(body);assert.equal(rows.length,50);
 assert.deepEqual(rows.map(r=>({name:r.licenseeName,identifier:r.licenseNumber})),actual.rows.map(r=>({name:r.name,identifier:r.identifier})));
 assert.equal(rows.find(r=>r.licenseNumber==='8915').licenseActivity,'Apartment');
});
