// The staging page requests one verified tab explicitly; no background polling.
(() => {
  'use strict';
  const origin = 'https://charityclarity-final-four-29-2.onrender.com';
  if (location.origin !== origin || self !== top) return;
  document.documentElement.dataset.ccOkVerifiedFiling = '1';
  document.documentElement.dataset.ccOkFirstPass = '1';
  window.addEventListener('message', async event => {
    const m=event.data;
    if(event.source!==window || event.origin!==origin || m?.channel!=='cc-ok-first-request' ||
       !['start','resume','open','cancel'].includes(m.command) || typeof m.callId!=='string' || m.callId.length>64)return;
    let response;
    try {response=await chrome.runtime.sendMessage({action:'ok-first-pass',command:m.command,id:m.id,name:m.name,terms:m.terms});}
    catch {response={error:'The Oklahoma connector disconnected.'};}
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
