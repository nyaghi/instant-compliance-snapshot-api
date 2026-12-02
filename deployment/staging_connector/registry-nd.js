/* Collect only the public charitable search and its selected detail. */
(() => {
  'use strict';
  const source = 'https://firststop.sos.nd.gov/search/charitable';
  if (window !== top || location.href !== source) return;
  const documentId = crypto.randomUUID();
  const input = () => document.querySelector('input[placeholder*="Search by name"],input[aria-label*="Search by name"]');
  const visible = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const text = e => e?.innerText.trim() || '';
  const findButton = name => [...document.querySelectorAll('main button')].find(b => visible(b) && text(b) === name);
  const rows = () => [...document.querySelectorAll('main tr.div-table-row')].filter(visible);
  const rowData = r => ({name:text(r.cells[0]?.querySelector('span.cell')), identifier:text(r.cells[1]), raw_status:text(r.cells[2])});
  const drawer = () => [...document.querySelectorAll('[role="complementary"]')].find(visible);
  const rootReady = () => location.href === source && visible(input()) &&
    text(document.querySelector('main h1')) === 'Charitable Organizations Search';
  let completed = null, busy = false;
  async function until(read, deadline) {
    while (Date.now() < deadline && location.href === source) {
      const value = read();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 75));
    }
    throw Error('North Dakota did not return a completed search');
  }
  function checkedFilters() {
    const labeled = (e, label) => [...e.labels || []].some(l => text(l) === label)
      || e.getAttribute('aria-label') === label || text(e.parentElement) === label;
    const radios = [...document.querySelectorAll('input[type=radio]')];
    const contains = radios.find(e => labeled(e,'Contains'));
    const starts = radios.find(e => labeled(e,'Starts with'));
    const active = [...document.querySelectorAll('input[type=checkbox]')].find(e => labeled(e,'Active entities only'));
    return contains?.checked === true && starts?.checked === false && active?.checked === false;
  }
  function detailData(q) {
    const open = drawer(), r = rows().find(r => r.classList.contains('selected') && rowData(r).identifier === q.identifier);
    if (!open || !r || text(open.querySelector('h4')) !== q.name || rowData(r).name !== q.name) return null;
    const fields = {};
    for (const row of open.querySelectorAll('tr.detail')) {
      const key = text(row.cells[0]);
      if (['Status','Registration Date','AR Due Date','AR Extended Due Date','Inactive Date','Principal Address'].includes(key)) {
        if (Object.hasOwn(fields,key)) return null;
        fields[key] = text(row.cells[1]);
      }
    }
    return fields.Status && fields.Status === rowData(r).raw_status ? fields : null;
  }
  async function collect(q, deadline) {
    if (!rootReady()) throw Error('FirstStop form unavailable');
    if (q.operation === 'detail') {
      if (!completed?.some(r => r.identifier === q.identifier && r.name === q.name)) throw Error('Unbound record');
      if (drawer()) {
        drawer().querySelector('button[aria-label="Close"]').click();
        await until(() => !drawer(),deadline);
      }
      const r = rows().find(r => rowData(r).identifier === q.identifier && rowData(r).name === q.name);
      if (!r) throw Error('Record changed');
      r.querySelector('[role=button],button').click();
      const fields = await until(() => detailData(q),deadline);
      return {name:q.name, identifier:q.identifier, fields};
    }
    completed = null;
    if (drawer()) {
      drawer().querySelector('button[aria-label="Close"]').click();
      await until(() => !drawer(),deadline);
    }
    if (!findButton('Search')) findButton('Advanced')?.click();
    const submit = await until(() => findButton('Search'),deadline);
    if (!checkedFilters()) throw Error('FirstStop search filters changed');
    const field = input();
    field.focus();
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,q.name);
    field.dispatchEvent(new InputEvent('input',{bubbles:true,composed:true,inputType:'insertText',data:q.name}));
    // FirstStop exposes validation through ARIA. The native button can still
    // accept a click when the portal considers the search criteria invalid.
    const accepted = () => field.isConnected && field.value === q.name && !field.disabled &&
      !submit.disabled && submit.getAttribute('aria-disabled') === 'false' &&
      submit.getAttribute('aria-invalid') !== 'true' && submit.getAttribute('aria-busy') !== 'true';
    await until(accepted,deadline);
    submit.focus();
    await until(accepted,deadline);
    // A prior grid or a newly edited textbox cannot prove a completed search.
    const old = document.querySelector('main [role=status],main h3');
    let acknowledged = false;
    const observer = new MutationObserver(records => {
      if (records.some(r => r.type === 'attributes' && r.target === field && r.attributeName === 'disabled' &&
          (field.disabled || r.oldValue !== null))) acknowledged = true;
    });
    observer.observe(field,{attributes:true,attributeOldValue:true,attributeFilter:['disabled']});
    try {
      submit.click();
      const evidence = await until(() => {
        if (field.disabled || old && !old.isConnected) acknowledged = true;
        if (!acknowledged || field.disabled || field.value !== q.name) return null;
        const empty = text(document.querySelector('main h3')).match(/^No results were found for\s+"([\s\S]+)"$/i);
        if (empty?.[1].trim() === q.name && !rows().length)
          return {term:q.name, contains:true, active_only:false, empty_term:q.name, total:0, rows:[]};
        const total = text(document.querySelector('main [role=status]')).match(/^Results:\s*([\d,]+)$/);
        if (!total) return null;
        const found = rows().map(rowData);
        if (!found.length || found.length !== Number(total[1].replaceAll(',','')) || found.length > 250 ||
            !found.every(r => /^\d{10}$/.test(r.identifier) && r.name && r.raw_status)) return null;
        return {term:q.name, contains:true, active_only:false, total:found.length, rows:found};
      },deadline);
      completed = evidence.rows;
      return evidence;
    } finally { observer.disconnect(); }
  }
  chrome.runtime.onMessage.addListener((m,sender,reply) => {
    if (sender.id !== chrome.runtime.id || location.href !== source) return;
    if (m.action === 'registry-ready') {
      reply({ready:rootReady(), url:source, documentId}); return;
    }
    const q=m.query;
    if (q?.state !== 'ND') return;
    if (m.action === 'registry-snapshot-metadata') {
      const fields = q.operation === 'detail' && detailData(q);
      if (!fields) { reply({}); return; }
      reply({url:source,document_id:documentId,source_detail:true,
        source_binding:JSON.stringify([q.identifier,q.name,fields]),
        public_text:text(document.querySelector('main')).slice(0,20000)});
      return;
    }
    if (m.action !== 'registry-nd' || busy) return;
    busy=true;
    collect(q,Date.now()+Math.min(20000,m.budgetMs || 20000))
      .then(data=>reply({ok:true,evidence:{query:q,complete:true,source_url:source,...data}}))
      .catch(()=>reply({ok:false,reason:'NY_CONNECTOR_ND_SOURCE_INCOMPLETE'}))
      .finally(()=>{busy=false;});
    return true;
  });
})();
