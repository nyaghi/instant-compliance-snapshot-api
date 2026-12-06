// The staging page requests one verified tab explicitly; no background polling.
(() => {
  'use strict';
  const origin = 'https://charityclarity-final-four-29-2.onrender.com';
  if (location.origin !== origin || self !== top) return;
  document.documentElement.dataset.ccOkVerifiedFiling = '1';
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
