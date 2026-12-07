// Read the public record the operator opened. Verification screens have no detail card.
(() => {
  'use strict';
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
    return {url:location.href, identifier:selected[1], name:fields['Entity Name'], status:fields.Status,
      address:fields['Entity Address'] || '', ein:fields.EIN || fields.FEIN || fields['Federal Tax ID'] || '', rows, clip};
  }
  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (message?.action !== 'ok-read-verified-detail' || sender.id !== chrome.runtime.id || sender.tab) return;
    const result = read();
    reply(result ? {result} : {verification:/complete the verification below to view entity detail/i.test(document.body.innerText),
      error:'Open the verified Oklahoma entity detail and its filing history.'});
  });
})();
