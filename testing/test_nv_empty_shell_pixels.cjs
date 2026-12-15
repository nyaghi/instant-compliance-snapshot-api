const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),zlib=require('node:zlib'),cp=require('node:child_process');
const input=JSON.parse(fs.readFileSync(process.env.CC_NV_PIXEL_INPUTS,'utf8'));
const candidate=fs.readFileSync('deployment/staging_connector/owned-source-pixels.js','utf8').replace(/\r\n/g,'\n');
const baseline=cp.execFileSync('git',['show','3eb5970:deployment/staging_connector/owned-source-pixels.js'],{encoding:'utf8'}).replace(/\r\n/g,'\n');
let current,closed=0;
function load(source){
 const scope={module:{exports:{}},chrome:{debugger:{onEvent:{addListener(){}}}},
   Blob,atob:s=>Buffer.from(s,'base64').toString('binary'),Date,setTimeout,clearTimeout,
   createImageBitmap:async()=>({width:current.original_width,height:current.original_height,close:()=>closed++}),
   OffscreenCanvas:class{
     constructor(w,h){assert.equal(w,current.width);assert.equal(h,current.height);}
     getContext(){return{drawImage(){},getImageData(){return{data:current.rgba};}};}
   }};
 vm.runInNewContext(source,scope);return scope.module.exports;
}
function select(row){current={...row,rgba:zlib.inflateSync(Buffer.from(row.rgba_zlib_b64,'base64'))};}
const old=load(baseline),fixed=load(candidate);
(async()=>{
 for(const name of ['capture','coversViewport','image','nvVeilInPixels','nvDetailVeiled'])
   assert.equal(fixed[name].toString(),old[name].toString(),name+' must remain byte equivalent');
 select(input.bad);assert.equal(await old.nvDetailVeiled(current.jpeg_b64,true),false);
 assert.equal(await fixed.nvDetailVeiled(current.jpeg_b64,true),true);
 assert.equal(await fixed.nvDetailVeiled(current.jpeg_b64,false),false,'later-page behavior is unchanged');
 for(const row of input.actual_healthy){select(row);assert.equal(await fixed.nvDetailVeiled(row.jpeg_b64,true),false);assert.equal(await old.nvDetailVeiled(row.jpeg_b64,true),false);}
 assert.equal(input.records.length,500);assert.equal(new Set(input.records.map(r=>r.ein)).size,500);
 const rows=[];
 for(const record of input.records){
   select(input.bad);const original=current.jpeg_b64;
   assert.equal(await fixed.nvDetailVeiled(original,true),true);
   assert.equal(current.jpeg_b64,original,'quality inspection cannot edit source pixels');
   select(record);assert.equal(await fixed.nvDetailVeiled(record.jpeg_b64,true),false);
   assert.equal(await old.nvDetailVeiled(record.jpeg_b64,true),false);
   rows.push({name:record.name,ein:record.ein,bad_frame_rejected:true,painted_record_preserved:true});
 }
 assert.equal(closed,3+input.actual_healthy.length*2+500*3);
 const proof={passed:true,state:'NV',distinct_organizations:500,controlled_pixel_cases:1500,actual_bad_original_frame_tested:true,
   actual_healthy_control_images:input.actual_healthy.length,shared_capture_function_unchanged:true,
   existing_NV_first_panel_predicate_only:true,live_searches:0,decoded_bitmaps_closed:closed,rows};
 if(process.env.CC_NV_CLIENT_PIXEL_PROOF500)fs.writeFileSync(process.env.CC_NV_CLIENT_PIXEL_PROOF500,JSON.stringify(proof,null,2));
 console.log(JSON.stringify({...proof,rows:undefined}));
})().catch(error=>{console.error(error);process.exitCode=1;});
