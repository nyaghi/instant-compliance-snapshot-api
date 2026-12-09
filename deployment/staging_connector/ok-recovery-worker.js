// Read only a single, explicitly selected organization in the staging user's window.
chrome.runtime.onMessage.addListener((request, sender, reply) => {
  if (request?.action !== 'ok-read-selected' || sender.id !== chrome.runtime.id || !sender.tab
      || sender.frameId !== 0 || new URL(sender.url).origin !== 'https://charityclarity-final-four-29-2.onrender.com') return;
  async function read() {
    const normalized = value => value.trim().normalize('NFKC').toLowerCase().replace(/[^a-z0-9]/g, '');
    if (typeof request.expectedName !== 'string' || !normalized(request.expectedName) || request.expectedName.length > 500
        || typeof request.identifier !== 'string' || !/^\d{0,20}$/.test(request.identifier)) throw Error('Invalid Oklahoma request.');
    const tabs = await chrome.tabs.query({windowId:sender.tab.windowId,url:'https://business.sos.ok.gov/corp/charityDetail.aspx*'});
    const plausible = tabs.filter(tab => /^https:\/\/business\.sos\.ok\.gov\/corp\/charityDetail\.aspx\?id=\d+$/.test(tab.url)
      && (!request.identifier || tab.url.endsWith('?id=' + request.identifier)));
    // Never inspect unrelated detail tabs when there is no state-issued identifier to select by.
    if (plausible.length !== 1) throw Error('Keep one verified Oklahoma filing open in this window, then use it here.');
    const tab = plausible[0];
    const response = await chrome.tabs.sendMessage(tab.id, {action:'ok-read-verified-detail'}, {frameId:0});
    if (!response?.result) throw Error(response?.error || 'The Oklahoma detail is unavailable.');
    const row = response.result;
    if (row.url !== tab.url || normalized(row.name) !== normalized(request.expectedName))
      throw Error('The verified filing name differs from the organization on this Aurora row.');
    return captureOklahomaDetail(tab.id, row);
  }
  read().then(reply, error => reply({error:error.message || 'Oklahoma source unavailable.'}));
  return true;
});

async function captureOklahomaDetail(tabId, row, allowCertificateOnly = false) {
    const target = {tabId};
    const {clip: originalClip, ...expected} = row;
    async function current() {
      if ((await chrome.tabs.get(tabId)).url !== row.url) throw Error('The Oklahoma tab navigated away from the selected filing.');
      const response = await chrome.tabs.sendMessage(tabId, {action:'ok-read-verified-detail'}, {frameId:0});
      if (!response?.result) throw Error('The Oklahoma filing history is no longer available.');
      const {clip, ...identity} = response.result;
      if (JSON.stringify(identity) !== JSON.stringify(expected)) throw Error('The Oklahoma filing fields changed during capture.');
      return clip;
    }
    await chrome.debugger.attach(target,'1.3');
    const deadline = Date.now() + 6000;
    try {
      for (let attempt = 0; attempt < 2; attempt++) {
        const clip = await current();
        const remaining = deadline - Date.now();
        if (remaining <= 0) throw Error('The Oklahoma detail capture timed out.');
        let timer;
        let data;
        const timeout = Error('The Oklahoma detail capture timed out.');
        try {
          ({data} = await Promise.race([chrome.debugger.sendCommand(target, 'Page.captureScreenshot',
            {format:'jpeg',quality:85,clip,captureBeyondViewport:true}), new Promise((_, reject) => {
              timer = setTimeout(() => reject(timeout), remaining);
            })]));
        } catch (error) {
          if (error !== timeout || !allowCertificateOnly) throw error;
          // Re-read the same filing history before handing its original certificate to staging.
          await current();
          return {result:{...row, capture_error:'screenshot_timeout'}};
        } finally { clearTimeout(timer); }
        const after = await current();
        if (data && data.length <= 3000000 && JSON.stringify(after) === JSON.stringify(clip))
          return {result:{...row,clip,image:data}};
        if (attempt && allowCertificateOnly && data && data.length <= 3000000) {
          // current() rechecked the filing URL, identity, status and every filing row.
          return {result:{...row, capture_error:'layout_changed'}};
        }
        if (attempt) throw Error(!data ? 'Oklahoma returned an empty image.' : data.length > 3000000 ?
          'The Oklahoma image exceeded the evidence size limit.' : 'The Oklahoma page layout moved during both captures.');
      }
    } finally {
      await chrome.debugger.detach(target).catch(() => {});
    }
}
