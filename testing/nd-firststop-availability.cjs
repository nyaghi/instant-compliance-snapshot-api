const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('deployment/staging_connector/registry-worker.js','utf8');
const roster = JSON.parse(fs.readFileSync(process.argv[2],'utf8').replace(/^\uFEFF/,''));
const form = 'https://firststop.sos.nd.gov/search/charitable';
const endpoint = 'https://firststop.sos.nd.gov/api/Records/charitablesearch';
async function run(){
  let tab, observer, response;
  const ctx = vm.createContext({URL, owned:new Set([42]), isActive:()=>true,
    P:{validQuery:()=>true,registryAllowed:()=>true},
    chrome:{tabs:{get:async()=>tab},debugger:{attach:async()=>{},detach:async()=>{},sendCommand:async()=>{},
      onEvent:{addListener:f=>{observer=f;},removeListener:()=>{observer=null;}}}},
    fixtureMessage:async(job,{query})=>{
      const source={tabId:42}, request={url:endpoint,method:'POST',postData:JSON.stringify({
        SEARCH_VALUE:query.name,STARTS_WITH_YN:false,ACTIVE_ONLY_YN:false})};
      observer(source,'Network.requestWillBeSent',{requestId:'req',documentURL:form,request});
      observer(source,'Network.responseReceived',{requestId:'req',response:{url:endpoint,status:response,mimeType:'application/json'}});
      return {ok:response===200,evidence:{term:query.name}};
    }});
  vm.runInContext(source,ctx);
  ctx.registryMessage=ctx.fixtureMessage;
  ctx.registryNavigate=async job=>{job.tab=42;throw Error('NY_CONNECTOR_TAB_READY_TIMEOUT');};
  for(const org of roster){
    const q={state:'ND',operation:'search',name:org.name};
    const job=()=>({tab:null,registryState:'ND',sender:{url:'https://staging.example'},activeExpiresAt:Date.now()+12000});
    for(const [url,status,title,expected] of [[form,'complete','Security Check','ND_FORM_UNAVAILABLE'],
      [form,'complete','Connection timed out','ND_FORM_UNAVAILABLE'],[form,'loading','','ND_FORM_UNAVAILABLE'],[form,'complete','Charitable Organizations','TAB_READY_TIMEOUT'],
      ['about:blank','loading','','TAB_READY_TIMEOUT']]){
      tab={id:42,url,status,title};
      await assert.rejects(ctx.performRegistryQueryInner(job(),q),new RegExp(expected));
    }
    tab={id:42,url:form};
    for(response of [403,429,503,200,400]){
      const call=ctx.firststopSearch({...job(),tab:42},q);
      if(response===200)assert.equal((await call).evidence.term,org.name);
      else await assert.rejects(call,response===400?/ND_SOURCE_INCOMPLETE/:/ND_SEARCH_UNAVAILABLE/);
      assert.equal(observer,null);
    }
  }
  console.log(roster.length+' identities passed ten North Dakota transport controls each');
}
run().catch(err=>{console.error(err);process.exitCode=1;});
