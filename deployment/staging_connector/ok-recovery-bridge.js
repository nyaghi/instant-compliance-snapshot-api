// The staging page requests one verified tab explicitly; no background polling.
(() => {
  'use strict';
  const origin = 'https://charityclarity-final-four-29-2.onrender.com';
  if (location.origin !== origin || self !== top) return;
  document.documentElement.dataset.ccOkVerifiedFiling = '1';
  document.documentElement.dataset.ccOkFirstPass = '1';
  document.documentElement.dataset.ccOkSelectedDetail = '1';
  let boundedSourceWait=false;
  chrome.runtime.sendMessage({action:'ok-source-wait-capability'}).then(response=>{
    if(response?.ok!==true||response.capability!=='bounded-source-wait-v1')return;
    boundedSourceWait=true;document.documentElement.dataset.ccOkSourceWait='1';
  }).catch(()=>{});
  chrome.runtime.sendMessage({action:'ok-final-response-capability'}).then(response=>{
    if(response?.ok!==true||response.capability!=='accepted-final-response-v1')return;
    const mark=()=>{if(document.documentElement)document.documentElement.dataset.ccOkAcceptedFinal='1';};
    if(document.documentElement)mark();else document.addEventListener('DOMContentLoaded',mark,{once:true});
  }).catch(()=>{});
  const firstPassCalls=new Map();
  chrome.runtime.onMessage.addListener((message,sender)=>{
    if(sender.id!==chrome.runtime.id || sender.tab || !['ok-filing-opened','ok-detail-stage'].includes(message?.action))return;
    const callId=firstPassCalls.get(message.id);
    if(callId)window.postMessage({channel:'cc-'+message.action,callId,filing:message.filing,stage:message.stage,receipts:message.receipts,name:message.name},origin);
  });
  window.addEventListener('message', async event => {
    const m=event.data;
    if(event.source!==window || event.origin!==origin || m?.channel!=='cc-ok-first-request' ||
       !['start','resume','selected-detail','open','cancel'].includes(m.command) || typeof m.callId!=='string' || m.callId.length>64)return;
    const track=['start','selected-detail'].includes(m.command) && !firstPassCalls.has(m.id);
    if(track)firstPassCalls.set(m.id,m.callId);
    let response;
    try {response=await chrome.runtime.sendMessage({action:'ok-first-pass',command:m.command,id:m.id,name:m.name,terms:m.terms,filing:m.filing,sourceRun:m.sourceRun,ein:m.ein,sourceKeys:m.sourceKeys,
      ...(m.command==='start'&&boundedSourceWait&&m.sourceWait==='bounded-source-wait-v1'?{sourceWait:'bounded-source-wait-v1'}:{})});}
    catch {response={error:'The Oklahoma connector disconnected.'};}
    finally {if(track)firstPassCalls.delete(m.id);}
    window.postMessage({channel:'cc-ok-first-response',callId:m.callId,response},origin);
  });
  window.addEventListener('message', async event => {
    const request = event.data;
    if (event.source !== window || event.origin !== origin || request?.channel !== 'cc-ok-verified-request'
        || typeof request.id !== 'string' || request.id.length > 64) return;
    let response;
    try {
      response = await chrome.runtime.sendMessage({action:'ok-read-selected', expectedName:request.name,
        identifier:request.identifier});
    } catch {
      response = {error:'The Oklahoma connector disconnected. Your original result is still available.'};
    }
    window.postMessage({channel:'cc-ok-verified-response', id:request.id, response}, origin);
  });
})();
