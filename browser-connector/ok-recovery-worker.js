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
    const target = {tabId:tab.id};
    await chrome.debugger.attach(target,'1.3');
    let timer;
    try {
      if ((await chrome.tabs.get(tab.id)).url !== tab.url) throw Error('The Oklahoma tab changed during capture.');
      const capture = chrome.debugger.sendCommand(target, 'Page.captureScreenshot',
        {format:'jpeg',quality:85,clip:row.clip,captureBeyondViewport:true});
      const {data} = await Promise.race([capture, new Promise((_, reject) => {
        timer = setTimeout(() => reject(Error('The Oklahoma detail capture timed out.')), 6000);
      })]);
      const after = await chrome.tabs.sendMessage(tab.id, {action:'ok-read-verified-detail'}, {frameId:0});
      if (!data || data.length > 3000000 || JSON.stringify(after?.result) !== JSON.stringify(row))
        throw Error('The Oklahoma record changed during capture. Check the open filing.');
      return {result:{...row,image:data}};
    } finally {
      clearTimeout(timer);
      await chrome.debugger.detach(target).catch(() => {});
    }
  }
  read().then(reply, error => reply({error:error.message || 'Oklahoma source unavailable.'}));
  return true;
});
