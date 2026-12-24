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

// Only use a viewport frame when the complete selected filing card is inside it.
async function visibleOklahomaCard(tabId, clip, deadline) {
  const viewport = async () => (await chrome.debugger.sendCommand({tabId}, 'Page.getLayoutMetrics')).cssVisualViewport;
  const before = await viewport();
  if (!before || before.scale !== 1 || clip.scale !== 1 ||
      ![clip.x, clip.y, clip.width, clip.height, before.pageX, before.pageY,
        before.clientWidth, before.clientHeight].every(Number.isFinite) ||
      clip.width <= 0 || clip.height <= 0 ||
      clip.x < before.pageX || clip.y < before.pageY ||
      clip.x + clip.width > before.pageX + before.clientWidth ||
      clip.y + clip.height > before.pageY + before.clientHeight) return null;
  if (Date.now() >= deadline) return null;
  const frame = await CCOwnedSourcePixels.capture(tabId,
    {format:'jpeg',quality:85,captureBeyondViewport:false}, {deadline,alive:()=>Date.now()<deadline,verifyFrameSize:true});
  if (Date.now() >= deadline) return null;
  const after = await viewport();
  if (!after || !['scale','zoom','pageX','pageY','clientWidth','clientHeight'].every(k => before[k] === after[k]))
    return null;
  const zoom = before.zoom ?? 1;
  if (!Number.isFinite(zoom) || zoom <= 0 || zoom > 5) return null;
  const left = Math.floor((clip.x-before.pageX)*zoom), top = Math.floor((clip.y-before.pageY)*zoom);
  const width = Math.ceil((clip.x+clip.width-before.pageX)*zoom)-left;
  const height = Math.ceil((clip.y+clip.height-before.pageY)*zoom)-top;
  if (width*height > 7000000 || Date.now() >= deadline) return null;
  const bytes = Uint8Array.from(atob(frame.data), c => c.charCodeAt(0));
  const bitmap = await createImageBitmap(new Blob([bytes], {type:'image/jpeg'}));
  try {
    if (left+width > bitmap.width || top+height > bitmap.height) return null;
    const canvas = new OffscreenCanvas(width,height);
    canvas.getContext('2d').drawImage(bitmap,left,top,width,height,0,0,width,height);
    const jpeg = await canvas.convertToBlob({type:'image/jpeg',quality:0.85});
    if (!jpeg.size || jpeg.size > 2250000 || Date.now() >= deadline) return null;
    const raw = new Uint8Array(await jpeg.arrayBuffer());
    let binary = '';
    for (let start=0; start<raw.length; start+=8192)
      binary += String.fromCharCode(...raw.subarray(start,start+8192));
    return btoa(binary);
  } finally { bitmap.close(); }
}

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
    let fittedViewport = false;
    try {
      for (let attempt = 0; attempt < 2; attempt++) {
        let clip = await current();
        const remaining = deadline - Date.now();
        if (remaining <= 0) throw Error('The Oklahoma detail capture timed out.');
        let timer;
        let data;
        const timeout = Error('The Oklahoma detail capture timed out.');
        try {
          const pixels = async () => {
            if (typeof CCOwnedSourcePixels !== 'undefined') {
              const layout = (await chrome.debugger.sendCommand(target,'Page.getLayoutMetrics')).cssVisualViewport;
              // A long filing history can stall captureBeyondViewport even
              // when the selected card is fully loaded. Fit that unchanged
              // card in this request-owned renderer, then use the existing
              // original-frame reader. Never shrink the source or substitute
              // a partial viewport for its complete filing card.
              if (layout && layout.scale === 1 && clip.scale === 1 &&
                  [clip.x,clip.y,clip.width,clip.height,layout.pageX,layout.pageY,
                    layout.clientWidth,layout.clientHeight].every(Number.isFinite) &&
                  clip.x >= layout.pageX && clip.y >= layout.pageY &&
                  clip.x + clip.width <= layout.pageX + layout.clientWidth &&
                  clip.y + clip.height > layout.pageY + layout.clientHeight) {
                const viewport = (await chrome.debugger.sendCommand(target,'Runtime.evaluate',{
                  expression:'({width:innerWidth,ratio:devicePixelRatio})',returnByValue:true
                }))?.result?.value;
                const height = Math.ceil(clip.y + clip.height - layout.pageY + 2);
                if (viewport && Number.isFinite(viewport.width) && viewport.width >= layout.clientWidth &&
                    viewport.width <= 4096 && height <= 8192 && viewport.width * height <= 20000000 &&
                    Number.isFinite(viewport.ratio) && viewport.ratio > 0 && viewport.ratio <= 4 &&
                    Date.now() < deadline) {
                  await chrome.debugger.sendCommand(target,'Emulation.setDeviceMetricsOverride',{
                    width:Math.ceil(viewport.width),height,deviceScaleFactor:viewport.ratio,mobile:false
                  });
                  fittedViewport = true;
                  clip = await current();
                }
              }
              const frame = await visibleOklahomaCard(tabId, clip, Math.min(deadline,Date.now()+2500)).catch(() => null);
              if (frame && frame.length <= 3000000) return {data:frame};
              if (Date.now() >= deadline) throw timeout;
              // A slow or moved tab must still belong to this exact filing.
              if (JSON.stringify(await current()) !== JSON.stringify(clip)) return {};
              if (Date.now() >= deadline) throw timeout;
            }
            return chrome.debugger.sendCommand(target, 'Page.captureScreenshot',
            {format:'jpeg',quality:85,clip,captureBeyondViewport:true});
          };
          ({data} = await Promise.race([pixels(), new Promise((_, reject) => {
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
      if (fittedViewport) await chrome.debugger.sendCommand(target,'Emulation.clearDeviceMetricsOverride').catch(() => {});
      await chrome.debugger.detach(target).catch(() => {});
    }
}
