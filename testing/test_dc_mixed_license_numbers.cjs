const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const reader=require('../deployment/staging_connector/dc-boss-discovery.js');
const fixture=JSON.parse(fs.readFileSync('testing/fixtures/dc-boss-discovery-source.json','utf8'));
test('500 distinct mixed licensing responses retain unrelated alphanumeric permits',()=>{
 const roster=JSON.parse(fs.readFileSync(process.env.CC_DC_MIXED_ROSTER500,'utf8'));
 assert.equal(roster.length,500);assert.equal(new Set(roster.map(x=>x.ein)).size,500);
 for(const org of roster){
  const body=structuredClone(fixture.search);body.data.licensingResults[0].licenseeName=org.name;
  for(const number of ['VEB-03486','23CAP-00000029','VSP-01747']){
   const row=structuredClone(body.data.licensingResults[0]);row.licenseeName='Unrelated Vendor Example';
   row.licenseNumber=number;row.licenseActivity='Street Vending Business';row.licenseMultipleActivties=null;
   body.data.licensingResults.push(row);
  }
  assert.equal(reader.publicRows(body).length,4);
  for(const number of ['', '-----','NO-DIGITS','a2345','VEB--03486','VEB-03486\n','X'.repeat(33),'<12345>']){
   const bad=structuredClone(body);bad.data.licensingResults[1].licenseNumber=number;
   assert.throws(()=>reader.publicRows(bad),/source_row_invalid/);
  }
 }
});
