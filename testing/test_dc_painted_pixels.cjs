// Native source bytes are retained; compositor timing is a supplemental model.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('deployment/staging_connector/dc-boss-source.js','utf8');
const cases=JSON.parse(fs.readFileSync('testing/fixtures/dc-native-pixel-binding-20261229/source.json','utf8')).cases;
function fixture(c,{focused=false,stalled=false,cancel=false}={}){
 const calls=[];let painted=false,active=true,photos=0;
 const old=fs.readFileSync('testing/fixtures/dc-native-pixel-binding-20261229/'+c.photos[0].image_file).toString('base64');
 const fresh=fs.readFileSync('testing/fixtures/dc-native-pixel-binding-20261229/'+c.photos[1].image_file).toString('base64');
 const scope={module:{exports:{}},Date,URL,setTimeout,clearTimeout,Promise,
  chrome:{debugger:{sendCommand:async(_tab,method,p)=>{calls.push([method,p]);
   if(method==='Runtime.evaluate'&&p.expression==='document.hasFocus()')return{result:{value:focused}};
   if(method==='Runtime.evaluate'){if(stalled)return new Promise(()=>{});painted=true;if(cancel)active=false;return{result:{value:true}};}
   return{};
  }}},CCOwnedSourcePixels:{capture:async(_tab,_options,limits)=>{if(!limits.alive())throw Error('not_owned');photos++;return{data:painted?fresh:old};}}};
 vm.runInNewContext(source,scope);
 return{capture:scope.module.exports.paintedPixels,calls,old,fresh,photos:()=>photos,alive:()=>active};
}
test('three real multi-license sources discard the old compositor frame and retain only the painted original',async()=>{
 for(const c of cases){const f=fixture(c);const end=Date.now()+1000;
  const result=await f.capture(9,{format:'jpeg',captureBeyondViewport:false},{deadline:end,alive:f.alive});
  assert.equal(result.data,f.fresh);assert.notEqual(result.data,f.old);assert.equal(f.photos(),2);assert.ok(Date.now()<end);
  const focus=f.calls.filter(c=>c[0]==='Emulation.setFocusEmulationEnabled').map(c=>c[1].enabled);assert.deepEqual(focus,[true,false]);
 }
});
test('paint timeout, cancellation and an already focused renderer preserve ownership and cleanup',async()=>{
 for(const options of [{stalled:true},{cancel:true}]){
  const f=fixture(cases[0],options);await assert.rejects(f.capture(9,{},{deadline:Date.now()+60,alive:f.alive}));
  assert.equal(f.photos(),1);assert.equal(f.calls.at(-1)[1].enabled,false);
 }
 const focused=fixture(cases[0],{focused:true});await focused.capture(9,{},{deadline:Date.now()+1000,alive:focused.alive});
 assert.equal(focused.calls.filter(c=>c[0]==='Emulation.setFocusEmulationEnabled').length,0);
});
