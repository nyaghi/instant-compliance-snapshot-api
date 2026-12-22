// Three own-source recovery controls. Lookup transport is an offline double;
// authentic denials and actual candidate source replays remain distinguished.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),{createHash}=require('node:crypto');
const root=path.resolve(__dirname,'..'),fixtures=path.join(__dirname,'fixtures/ms-source-recovery-20261222');
const controls=JSON.parse(fs.readFileSync(path.join(fixtures,'controls.json'),'utf8'));
const code=fs.readFileSync(path.join(root,'deployment/post-run-recovery.js'),'utf8');
for(const control of controls)test(`original MS source denial automatically retries a single-state result: ${control.ein}`,async()=>{
 const raw=fs.readFileSync(path.join(fixtures,control.source_response.file));
 assert.equal(createHash('sha256').update(raw).digest('hex'),control.source_response.sha256);
 const capture=JSON.parse(raw);assert.equal(capture.query,control.original_query);
 assert.equal(JSON.parse(capture.request.body).entityName,capture.query);assert.equal(capture.response.status,200);
 const ctx={AbortController,performance,setTimeout,clearTimeout};vm.createContext(ctx);
 vm.runInContext(code+';this.factory=createPostRunRecovery;',ctx);
 const first=structuredClone(control.first),original=structuredClone(first),events=[];
 let current=first,calls=0,commits=0;
 const recovery=ctx.factory({lookup:async(row,context,signal)=>{
  assert.equal(row,first);assert.equal(row.state,'MS');assert.equal(signal.aborted,false);calls++;
  return structuredClone(control.next);
 },contains:row=>row===current,commit:(row,next)=>{assert.equal(row,current);commits++;current=next;},
 display(){},rowBusy(){},historyOnly:row=>row.status==='Not Registered',statusLabel:row=>row.status,observe:event=>events.push(event)});
 await recovery.start([first],{mode:'standard'});
 assert.equal(calls,1);assert.equal(commits,1);assert.equal(current.status,control.next.status);
 assert.equal(current.ein.replace(/\D/g,''),control.ein);assert.equal(current.state,'MS');
 assert.deepEqual(first,original);assert.equal(current.success,true);
});
