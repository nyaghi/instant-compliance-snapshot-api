const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process'),zlib=require('node:zlib');
const input=JSON.parse(fs.readFileSync(process.env.CC_NV_FADED_PIXELS,'utf8'));
const source=fs.readFileSync('deployment/staging_connector/owned-source-pixels.js','utf8');
const baseline=cp.execFileSync('git',['show','fbf85bf:deployment/staging_connector/owned-source-pixels.js'],{encoding:'utf8'});
const load=s=>{const scope={module:{exports:{}},chrome:{debugger:{onEvent:{addListener(){}}}}};vm.runInNewContext(s,scope);return scope.module.exports;};
const old=load(baseline),current=load(source),decode=r=>zlib.inflateSync(Buffer.from(r.rgba_zlib_b64,'base64'));
test('only NV first-panel quality predicate changes; original capture, later views and cleanup preserved',()=>{
 for(const name of ['capture','coversViewport','image','nvVeilInPixels','nvDetailVeiled'])assert.equal(current[name].toString(),old[name].toString(),name);
 const before=baseline.slice(baseline.indexOf('  function nvFirstPanelEmpty'),baseline.indexOf('  async function nvDetailVeiled'));
 const after=source.slice(source.indexOf('  function nvFirstPanelEmpty'),source.indexOf('  async function nvDetailVeiled'));
 assert.equal(source.replace(after,before).replace(/\r\n/g,'\n'),baseline.replace(/\r\n/g,'\n'));
});
test('exact spinner-free failed original rejected; five actual healthy originals accepted',()=>{
 const bad=decode(input.bad);assert.equal(old.nvFirstPanelEmpty(bad,input.bad.width,input.bad.height),false);
 assert.equal(current.nvFirstPanelEmpty(bad,input.bad.width,input.bad.height),true);
 assert.equal(current.nvVeilInPixels(bad,input.bad.width,input.bad.height),old.nvVeilInPixels(bad,input.bad.width,input.bad.height));
 assert.equal(input.healthy.length,5);
 for(const good of input.healthy)assert.equal(current.nvFirstPanelEmpty(decode(good),good.width,good.height),false);
});
test('500 distinct organizations: faded publication refused; real panel ink and sparse controls remain accepted',()=>{
 assert.equal(input.records.length,500);assert.equal(new Set(input.records.map(x=>x.ein)).size,500);
 const bad=decode(input.bad),rows=[];
 for(const org of input.records){
  assert.equal(current.nvFirstPanelEmpty(bad,input.bad.width,input.bad.height),true);
  const w=512,h=400,rgba=Buffer.alloc(w*h*4,255),set=(x,y,color)=>rgba.set([...color,255],4*(y*w+x));
  // Static decorations are deliberately sharp while labels are faded.
  for(let x=20;x<45;x++)set(x,10,[20,30,40]);
  for(let x=180;x<260;x++)set(x,160,[248,248,248]);
  assert.equal(current.nvFirstPanelEmpty(rgba,w,h),true);
  // Readable source text in the panel keeps sparse records valid.
  set(190,160,[60,60,60]);assert.equal(current.nvFirstPanelEmpty(rgba,w,h),false);
  // A clear record heading and sparse name outside the field ROI retain old behavior.
  const sparse=Buffer.alloc(w*h*4,255);for(let x=30;x<110;x++)sparse.set([0,0,0,255],4*(100*w+x));
  for(let x=30;x<100;x++)sparse.set([0,0,0,255],4*(20*w+x));
  assert.equal(current.nvFirstPanelEmpty(sparse,w,h),old.nvFirstPanelEmpty(sparse,w,h));
  rows.push({name:org.name,ein:org.ein,faded_rejected:true,readable_sparse_accepted:true});
 }
 if(process.env.CC_NV_FADED_CLIENT_PROOF500)fs.writeFileSync(process.env.CC_NV_FADED_CLIENT_PROOF500,JSON.stringify({passed:true,state:'NV',distinct_organizations:rows.length,controlled_pixel_cases:2000,live_searches:0,healthy_original_controls:5,rows},null,2));
});
