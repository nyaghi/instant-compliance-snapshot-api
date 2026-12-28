// Real source histories/PDF bytes; transport and local witness are controlled.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {webcrypto}=require('node:crypto');
const dir=__dirname+'/fixtures/ok-issued-ez-20261228';
const cases=JSON.parse(fs.readFileSync(dir+'/CASES.json','utf8'));
const original=fs.readFileSync(__dirname+'/../deployment/staging_connector/ok-first-pass-worker.js','utf8');
const source=original.replace('  async function cleanup(run) {','  globalThis.readOriginalsForTest=readSourceOriginals;\n  async function cleanup(run) {');
assert.notEqual(source,original);
(async()=>{
 const keys=await webcrypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},false,['sign','verify']);
 const publicKey=Buffer.from(await webcrypto.subtle.exportKey('raw',keys.publicKey)).toString('base64');
 const reports=[];
 for(const c of cases){
  const calls=[],raw=fs.readFileSync(dir+'/'+c.original);
  const context=vm.createContext({crypto:webcrypto,Date,URL,Uint8Array,TextEncoder,atob,btoa,
   chrome:{runtime:{onMessage:{addListener:()=>{}}},tabs:{sendMessage:async(id,m,options)=>{
    assert.equal(id,9);assert.equal(m.action,'ok-read-linked-original');assert.equal(m.document,c.document);
    assert.equal(m.filing,c.identifier);assert.deepEqual(JSON.parse(JSON.stringify(m.expected.rows)),[c.row]);
    assert.equal(options.frameId,0);calls.push(m);return{document:c.document,base64:raw.toString('base64')};
   }}}});
  vm.runInContext(source,context);
  context.testKeys=keys;context.testPublicKey=publicKey;
  vm.runInContext('okSourceKeyPair=async()=>testKeys;okSourceEnrollmentKey=async()=>testPublicKey',context);
  const run={sourceRun:'12345678-1234-1234-1234-123456789abc',ein:c.ein,tabId:9,sourceKeys:[publicKey]};
  const record={identifier:c.identifier,url:c.source_url,name:c.name,status:'Expired',ein:'',address:'',rows:[c.row]};
  const received=await context.readOriginalsForTest(run,record);
  assert.equal(received.length,1);assert.equal(calls.length,1);
  assert.equal(received[0].base64,raw.toString('base64'));
  const digest=Buffer.from(await webcrypto.subtle.digest('SHA-256',raw)).toString('hex');
  assert.equal(digest,c.original_sha256);
  const fields=['ok-source-v1',run.sourceRun,c.ein,c.identifier,c.source_url,c.name,'Expired','','',
    [[c.row.document,c.row.type,c.row.date,c.row.pages]],c.document,digest];
  assert(await webcrypto.subtle.verify({name:'ECDSA',hash:'SHA-256'},keys.publicKey,
   Buffer.from(received[0].signature,'base64'),Buffer.from(JSON.stringify(fields))));
  // Actual full history selection remains subject to newest-event guards.
  const newer={document:'1',type:'Notice of Cancellation',date:'January 5, 2024',pages:'1'};
  const guarded=await context.readOriginalsForTest(run,{...record,rows:[c.row,newer]});
  assert.equal(guarded.length,0);assert.equal(calls.length,1);
  reports.push({document:c.document,original_bytes_preserved:true,signature_scope_verified:true,passed:true});
 }
 console.log(JSON.stringify({passed:true,real_original_documents:reports.length,mode:'offline worker helper with controlled transport; supplemental binding controls',reports}));
})().catch(e=>{console.error(e);process.exitCode=1});
