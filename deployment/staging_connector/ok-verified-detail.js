// Read the public record the operator opened. Verification screens have no detail card.
(() => {
  'use strict';
  function readNameHistory(card) {
    const containers = card.querySelectorAll('[id$="_grdNameList"]');
    if (containers.length !== 1) return null;
    const container = containers[0];
    if (!container.getClientRects().length || container.querySelector('a[href*="Page$"]')) return null;
    const tables = container.matches('table') ? [container] : container.querySelectorAll('table');
    if (tables.length !== 1) return null;
    const grid = tables[0], expected = ['Name','Name Type','Name Status','Creation Date'];
    const headers = Array.from(grid.rows[0]?.cells || [], c => c.innerText.trim());
    if (headers.length !== 4 || headers.some((v,i) => v !== expected[i])) return null;
    const result = [];
    for (const row of grid.rows) {
      if (row.querySelector('th')) continue;
      const cells = Array.from(row.cells, c => c.innerText.trim());
      if (cells.length !== 4 || cells.some(v => !v || v.length > 500)) return null;
      result.push({name:cells[0],type:cells[1],status:cells[2],date:cells[3]});
    }
    return result.length && result.length <= 200 ? result : null;
  }
  function read() {
    const selected = /^https:\/\/business\.sos\.ok\.gov\/corp\/charityDetail\.aspx\?id=(\d+)$/.exec(location.href);
    const card = document.querySelector('#charityDetailCard');
    if (!selected || !card?.getClientRects().length) return null;
    const fields = {};
    for (const label of card.querySelectorAll('.entity-info-grid .entity-label')) {
      const value = label.nextElementSibling;
      if (value?.matches('.entity-value')) fields[label.innerText.trim().replace(/:$/, '')] = value.innerText.trim();
    }
    if (fields['Filing Number'] !== selected[1] || !fields['Entity Name'] || !fields.Status) return null;
    const container = document.querySelector('[id$="_grdFilingList"]');
    if (!container || container.querySelector('a[href*="Page$"], [aria-label*="Next page" i]')) return null;
    const tables = container.matches('table') ? [container] : container.querySelectorAll('table');
    if (tables.length !== 1) return null;
    const grid = tables[0];
    const headers = Array.from(grid.rows[0]?.cells || [], cell => cell.innerText.trim());
    const expected = ['View PDF', 'Document Number', 'Filing Type', 'Filing Date', 'Page Count'];
    if (headers.length !== expected.length || headers.some((header, i) => header !== expected[i])) return null;
    const rows = [];
    for (const row of grid.rows) {
      if (row.querySelector('th')) continue;
      const cells = Array.from(row.cells, cell => cell.innerText.trim());
      if (cells.length !== 5 || !/^\d+$/.test(cells[1])) return null;
      const link = row.cells[0].querySelector('a');
      const source = (link?.getAttribute('onclick') || '').match(/^\s*window\.open\(\s*["']\.\.\/CharityDocs\/(\d+)\.pdf["']\s*\);\s*return false;?\s*$/);
      if (!source || source[1] !== cells[1]) return null;
      rows.push({document:cells[1], type:cells[2], date:cells[3], pages:cells[4]});
    }
    if (!rows.length || rows.length > 200) return null;
    const rect = card.getBoundingClientRect();
    const clip = {x:rect.x + scrollX, y:rect.y + scrollY, width:rect.width, height:rect.height, scale:1};
    if (clip.x < 0 || clip.y < 0 || clip.width < 150 || clip.height < 80 || clip.width * clip.height > 7000000) return null;
    const nameHistory = readNameHistory(card);
    return {url:location.href, identifier:selected[1], name:fields['Entity Name'], status:fields.Status,
      ...(nameHistory ? {name_history:nameHistory} : {}),
      address:fields['Entity Address'] || '', ein:fields.EIN || fields.FEIN || fields['Federal Tax ID'] || '', rows, clip};
  }
  async function linkedOriginal(message) {
    const before = read();
    const matches = record => record?.identifier === message.filing &&
      record.rows.some(row => row.document === message.document);
    const expected = message.expected;
    if (!expected || !before || before.name !== expected.name || before.status !== expected.status ||
        before.ein !== expected.ein || before.address !== expected.address ||
        JSON.stringify(before.rows) !== JSON.stringify(expected.rows) ||
        JSON.stringify(before.name_history) !== JSON.stringify(expected.name_history)) return null;
    if (!matches(before) || !/^\d{1,16}$/.test(message.document)) return null;
    const url = new URL('/CharityDocs/' + message.document + '.pdf', location.origin).href;
    const signal = AbortSignal.timeout(4000);
    const response = await fetch(url, {mode:'same-origin', redirect:'error', cache:'no-store', signal});
    if (!response.ok || response.url !== url || !response.body) return null;
    const reader = response.body.getReader();
    const pieces = [];
    let length = 0;
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      length += value.length;
      if (length > 3000000) { await reader.cancel(); return null; }
      for (let i = 0; i < value.length; i += 8192)
        pieces.push(String.fromCharCode(...value.subarray(i, i + 8192)));
    }
    const bytes = pieces.join('');
    const after = read();
    if (!bytes.startsWith('%PDF-') || !matches(after) || after.name !== before.name ||
        after.status !== before.status || after.ein !== before.ein || after.address !== before.address || JSON.stringify(after.rows) !== JSON.stringify(before.rows) ||
        JSON.stringify(after.name_history) !== JSON.stringify(before.name_history)) return null;
    return {document:message.document, base64:btoa(bytes)};
  }
  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (sender.id !== chrome.runtime.id || sender.tab) return;
    if (message?.action === 'ok-read-linked-original') {
      linkedOriginal(message).then(reply, () => reply(null));
      return true;
    }
    if (message?.action !== 'ok-read-verified-detail') return;
    const result = read();
    reply(result ? {result} : {verification:/complete the verification below to view entity detail/i.test(document.body.innerText),
      error:'Open the verified Oklahoma entity detail and its filing history.'});
  });
})();
