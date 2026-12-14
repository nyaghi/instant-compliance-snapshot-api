/* Collect only the public charitable search and its selected detail. */
(() => {
  'use strict';
  const source = 'https://firststop.sos.nd.gov/search/charitable';
  if (window !== top || location.href !== source) return;
  const documentId = crypto.randomUUID();
  const input = () => document.querySelector('input[placeholder*="Search by name"],input[aria-label*="Search by name"]');
  const visible = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const text = e => e?.innerText.trim() || '';
  const rows = () => [...document.querySelectorAll('main tr.div-table-row')].filter(visible);
  const rowData = r => ({name:text(r.cells[0]?.querySelector('span.cell')), identifier:text(r.cells[1]), raw_status:text(r.cells[2])});
  // FirstStop marks the drawer aria-hidden as soon as Close succeeds. In a
  // background tab its exit animation can leave the old element in layout.
  const drawer = () => [...document.querySelectorAll('[role="complementary"]:not([aria-hidden="true"])')].find(visible);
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
  function dateKey(value) {
    const parts = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(value);
    return parts ? [parts[3], Number(parts[1]), Number(parts[2])].join('-') : null;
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
    // FirstStop can update the heading and selected row before replacing
    // the previous record's fields. Bind the filing date when the grid has one.
    const filed = dateKey(text(r.cells[3]));
    if (filed && dateKey(fields['Registration Date']) !== filed) return null;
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
    const submit = await until(() => {
      const button=document.querySelector('main button[aria-label="Execute search"]');
      return visible(button) && button.getAttribute('aria-hidden') !== 'true' && button;
    },deadline);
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
          return {term:q.name, empty_term:q.name, total:0, rows:[]};
        const total = text(document.querySelector('main [role=status]')).match(/^Results:\s*([\d,]+)$/);
        if (!total) return null;
        const found = rows().map(rowData);
        if (!found.length || found.length !== Number(total[1].replaceAll(',','')) || found.length > 250 ||
            !found.every(r => /^\d{10}$/.test(r.identifier) && r.name && r.raw_status)) return null;
        return {term:q.name, total:found.length, rows:found};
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
      if (q.operation !== 'detail') { reply({}); return; }
      // FirstStop exposes the new fields while its drawer is still sliding in.
      // The selected row alone does not prove those fields are in the screenshot.
      const ready = () => {
        const fields = detailData(q), panel = drawer();
        if (!fields || !panel) return null;
        // The opening animation can be created after the first readiness poll.
        for (const animation of panel?.getAnimations() || []) {
          if (!(animation instanceof CSSAnimation) || animation.animationName !== 'slide-in-right'
              || animation.effect?.target !== panel || animation.playState === 'finished') continue;
          const frames = animation.effect.getKeyframes();
          if (frames.length !== 2 || frames[0].transform !== 'translateX(0px)'
              || frames[1].transform !== 'translateX(-100%)') continue;
          try { animation.finish(); } catch { /* Use the existing bounded wait. */ }
        }
        const elements = [panel.querySelector('h4'), ...panel.querySelectorAll('tr.detail td')];
        if (!elements.every(el => {
          if (!el) return false;
          const box = el.getBoundingClientRect();
          return box.width > 0 && box.height > 0 && box.left >= -1 && box.right <= innerWidth + 1;
        })) return null;
        if (panel.getAnimations().some(a => a.playState === 'running' || a.pending)) return null;
        // A viewport image must include both the selected control number and all drawer fields.
        // An overlaid drawer can hide the selected row even within the viewport.
        const selected = rows().find(r => r.classList.contains('selected') && rowData(r).identifier === q.identifier);
        const fullView = [...elements, selected?.cells[1]].every(el => {
          if (!el) return false;
          const box = el.getBoundingClientRect();
          if (box.width <= 0 || box.height <= 0 || box.left < 0 || box.top < 0 ||
              box.right > document.documentElement.clientWidth || box.bottom > document.documentElement.clientHeight) return false;
          return el.contains(document.elementFromPoint(box.left+box.width/2,box.top+box.height/2));
        });
        return {url:source,document_id:documentId,source_detail:true,source_fields_visible:fullView,
          source_binding:JSON.stringify([q.identifier,q.name,fields]),
          public_text:text(document.querySelector('main')).slice(0,20000)};
      };
      const initial = ready();
      if (initial) { reply(initial); return; }
      until(ready,Date.now()+1200).then(reply,()=>reply({}));
      return true;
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
