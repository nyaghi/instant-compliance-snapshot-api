// Only operates the public charity search controls. Verification belongs to the state.
(() => {
  const searchUrl = 'https://business.sos.ok.gov/corp/charityInquiryFind.aspx';
  if (location.href !== searchUrl || window !== top) return;
  const normalize = value => value.trim().replace(/\s+/g, ' ');
  function nameForm() {
    const field = document.querySelector('input[name*="singlename" i]');
    const button = document.querySelector('input[id$="_SearchNameButton" i],button[id$="_SearchNameButton" i]');
    if ([field, button].every(el => el && !el.disabled && el.getClientRects().length) && !field.readOnly)
      return {field, button};
    return null;
  }
  function inspect() {
    const main = document.querySelector('main') || document.body;
    const text = main.innerText;
    if (/please wait for security verification|complete the verification|verify you are human|access denied/i.test(text))
      return {phase:'verification',rejected:/please wait for security verification to complete and try again/i.test(text)};
    const grid = main.querySelector('[id$="_EntityGridView"]');
    if (grid) {
      const rows = [];
      for (const row of grid.querySelectorAll('tr')) {
        const link = row.querySelector('a[href*="charityDetail.aspx"]');
        if (!link) continue;
        const id = link.innerText.trim();
        const href = new URL(link.href);
        const name = row.querySelector('[id$="_lblName"]')?.innerText || row.cells?.[1]?.innerText;
        if (!/^\d{1,20}$/.test(id) || href.href !== 'https://business.sos.ok.gov/corp/charityDetail.aspx?id='+id || !name?.trim())
          return {phase:'incomplete'};
        rows.push({id,name:normalize(name)});
      }
      const paged = !!main.querySelector('a[href*="Page$"]');
      if (rows.length) return {phase:'rows', rows, paged};
    }
    if (!grid && /^(?:no records found|no matching records(?: found)?|no results found)(?: with your search criteria)?[.!]?$/im.test(text))
      return {phase:'empty'};
    if (nameForm()) return {phase:'name'};
    if (main.querySelector('input[id$="_buttonOk" i]') && /search by name/i.test(text)) return {phase:'choose'};
    return {phase:'waiting'};
  }
  chrome.runtime.onMessage.addListener((m,sender,reply)=>{
    if (sender.id!==chrome.runtime.id || sender.tab || m?.action!=='ok-public-form') return;
    const state=inspect();
    // The site can remove its rejection message and leave the original form filled.
    // The worker sends this command only after observing the explicit rejection.
    if (m.command==='retry-rejected' && state.phase==='name') {
      const field=document.querySelector('input[name*="singlename" i]');
      const submit=document.querySelector('input[id$="_SearchNameButton" i],button[id$="_SearchNameButton" i]');
      if (field?.value === m.term && submit && !submit.disabled && submit.getClientRects().length) {
        reply({phase:'dispatched'}); submit.click(); return;
      }
      reply(state); return;
    }
    if (m.command==='inspect') {
      const value=state.phase==='name' ? nameForm()?.field.value : '';
      if(typeof m.term==='string' && value?.trim() && value!==m.term){
        reply({phase:'changed-name'});return;
      }
      reply(state);return;
    }
    if (m.command==='choose' && state.phase==='choose') {
      const choose=document.querySelector('input[id$="_buttonOk" i]');
      const radio=document.querySelector('input[type="radio"][id$="_RadioButtonList1_0"]');
      if(radio && !radio.checked) radio.click();
      if(radio && !radio.checked) {reply({phase:'incomplete'});return;}
      reply({phase:'dispatched'}); choose.click(); return;
    }
    if (m.command==='submit' && state.phase==='name' && typeof m.term==='string' && m.term.trim() && m.term.length<=300) {
      const field=document.querySelector('input[name*="singlename" i]');
      const submit=document.querySelector('input[id$="_SearchNameButton" i],button[id$="_SearchNameButton" i]');
      if (!submit || submit.disabled) {reply({phase:'waiting'});return;}
      field.value=m.term;field.dispatchEvent(new Event('input',{bubbles:true}));
      field.dispatchEvent(new Event('change',{bubbles:true}));
      reply({phase:'dispatched'}); submit.click(); return;
    }
    reply(state);
  });
})();
