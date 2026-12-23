/* Public DOM collection only. Identity and status are interpreted by the master. */
(() => {
  "use strict";
  if (window !== window.top) return;
  const IL = location.origin === "https://charitable.illinoisattorneygeneral.gov";
  const GA = location.origin === "https://verify.sos.ga.gov";
  const NV = location.origin === "https://orion.nv.gov";
  const TN = location.origin === "https://tncab.tnsos.gov";
  const NC = location.origin === "https://www.sosnc.gov";
  const AL = location.origin === "https://ago.igovsolution.net";
  const NM = location.origin === "https://secure.nmdoj.gov";
  const MS = location.origin === "https://charities.sos.ms.gov";
  if (!IL && !GA && !NV && !TN && !NC && !AL && !NM && !MS) return;
  const documentId = crypto.randomUUID();
  const text = el => (el?.innerText || "").replace(/\s+/g, " ").trim();
  const visible = el => !!el && el.getClientRects().length > 0;
  function wait(fn, ms = 25000, {root = document.documentElement, action, relevant, settle = 0, sameCandidate = null, trace = () => {}, signal = null, settlePulse = null} = {}) {
    // Observe before acting. Hidden-page timers may wake much later than the
    // DOM update; they are watchdogs, not the sole observers of completion.
    return new Promise((resolve, reject) => {
      const start = Date.now(), end = start + ms;
      let done = false, candidate = null, candidateAt = null, timer, settleTimer;
      const finish = (value, error) => {
        if (done) return;
        done = true; observer.disconnect(); clearTimeout(timer); clearTimeout(settleTimer);
        if (signal) signal.target.removeEventListener(signal.type, inspect);
        trace(error ? "incomplete" : "ready", Date.now()-start);
        error ? reject(error) : resolve(value);
      };
      const incomplete = () => finish(null, new Error("REGISTRY_RESPONSE_INCOMPLETE"));
      const settleCandidate = () => {
        if (done) return;
        // Only evidence observed within the original deadline can survive a
        // delayed watchdog. A later mutation invalidates this candidate.
        if (candidateAt === null || candidateAt + settle > end) return incomplete();
        try {
          const current=fn();
          if (!current || sameCandidate && !sameCandidate(candidate,current)) return incomplete();
          if (Date.now()-candidateAt < settle) return;
          finish(candidate);
        } catch (error) { finish(null, error); }
      };
      const inspect = () => {
        if (done) return;
        if (Date.now() > end) return incomplete();
        try {
          const value = fn();
          if (!value) { candidate = null; candidateAt = null; clearTimeout(settleTimer); return; }
          if (candidateAt !== null && sameCandidate?.(candidate, value)) return;
          clearTimeout(settleTimer);
          candidate = value; candidateAt = Date.now();
          trace("observed", candidateAt-start);
          if (!settle) return finish(value);
          if (settlePulse) {
            const observedAt=candidateAt;
            Promise.resolve().then(()=>settlePulse()).then(()=>{
              if (!done && candidateAt===observedAt) settleCandidate();
            }, error=>finish(null,error));
          } else settleTimer = setTimeout(settleCandidate, settle);
        } catch (error) { finish(null, error); }
      };
      const observer = new MutationObserver(list => {
        if (done) return;
        try { if (relevant && !relevant(list)) return; }
        catch (error) { return finish(null, error); }
        if (!sameCandidate) { candidate = null; candidateAt = null; clearTimeout(settleTimer); }
        inspect();
      });
      observer.observe(root, {childList:true, subtree:true, attributes:true, characterData:true,
        // ORION can finish restoring its Business tab/search choice using
        // only attributes. Those are inputs to registryDocumentReady; missing
        // their mutation leaves a complete form waiting until the watchdog.
        attributeFilter:["style", "class", "aria-busy", "disabled", "aria-disabled", "hidden",
          ...(NV ? ["aria-selected", "data-value"] : []), ...(TN ? ["aria-current"] : [])]});
      if (signal) signal.target.addEventListener(signal.type, inspect);
      timer = setTimeout(() => candidateAt === null ? incomplete() : settleCandidate(), ms);
      try { action?.(); inspect(); } catch (error) { finish(null, error); }
    });
  }
  function set(el, value) {
    if (!el) throw new Error("REGISTRY_FORM_CHANGED");
    const descriptor = Object.getOwnPropertyDescriptor(el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype, "value");
    descriptor.set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    if (el.value !== value) throw new Error("REGISTRY_FILTER_NOT_SET");
  }
  function gaRows() {
    const table = document.querySelector("#datagrid_results");
    if (!table) return null;
    // Georgia exposes both its six-column verification view and a city/state
    // view with an optional complaint link. A changed shape is incomplete
    // evidence; silently skipping its data rows would create false negatives.
    const tableRows = [...table.querySelectorAll(":scope > tbody > tr")];
    const header = tableRows[0], pager = tableRows.at(-1);
    const headings = [...(header?.children || [])].map(el=>text(el).toLowerCase());
    const combined = JSON.stringify(headings) === JSON.stringify(["full name","license #","profession","license type","status","address"]);
    const split = [7,8].includes(headings.length)
      && JSON.stringify(headings.slice(0,7)) === JSON.stringify(["full name","license number","profession","license type","license status","city","state"])
      && (headings.length === 7 || headings[7] === "");
    if ((!combined && !split) || ![...header.children].every(el=>el.tagName === "TH") || tableRows.length < 2)
      throw new Error("REGISTRY_COLUMNS_CHANGED");
    const rows = [];
    for (const tr of tableRows.slice(1,-1)) {
      const cells = [...tr.children];
      if (cells.length !== headings.length || !cells.every(el=>el.tagName === "TD")) throw new Error("REGISTRY_ROW_CHANGED");
      const link = cells[0].querySelector("a"), url = link && new URL(link.href);
      if (!url || url.origin !== location.origin || url.pathname !== "/verification/Details.aspx") throw new Error("REGISTRY_LINK_CHANGED");
      if (text(cells[2]) !== "Charities") throw new Error("REGISTRY_FILTER_CHANGED");
      if (text(cells[3]) === "Paid Solicitor") continue;
      // Legacy exemptions can expose an untranslated type code. Keep their
      // public rows for master identity filtering; this does not classify them.
      if (!["Charity", "Exempt Charity", "Private Foundations", "agency1prof0licType52004"].includes(text(cells[3]))) throw new Error("REGISTRY_FILTER_CHANGED");
      rows.push({name:text(cells[0]), identifier:text(cells[1]), location:combined ? text(cells[5]) : [text(cells[5]),text(cells[6])].filter(Boolean).join(", "), street:"", region:split ? text(cells[6]) : "", postal_code:"", detail_key:url.searchParams.get("result")});
    }
    const current = [...pager.querySelectorAll("span")].map(text).find(v => /^\d+$/.test(v));
    if (!current || pager.children.length !== 1) throw new Error("REGISTRY_PAGINATION_CHANGED");
    const next = [...pager.querySelectorAll("a")].find(a => text(a) === String(Number(current)+1) || text(a) === "...");
    return {rows, page:Number(current), next:!!next};
  }
  let ilCompletedSearch=null;
  function ilSearchInputs() {
    return ["Name","Address","City","StateCode","Zip","County","FEIN","FileNumber"]
      .map(key=>document.querySelector(`input[data-val-property-name="${key}"]`)?.value ?? null);
  }
  function ilSelectedVisibleRow(query) {
    if(!ilCompletedSearch||JSON.stringify(ilSearchInputs())!==ilCompletedSearch.inputs)return null;
    const grid=document.querySelector('.k-grid[id^="CharitiesPublicSearch_"]');
    if(!grid||[...grid.querySelectorAll('.k-loading-mask')].some(visible))return null;
    const headers=[...grid.querySelectorAll('.k-grid-header thead th')].map(h=>h.dataset.field);
    const number=headers.indexOf('FileNumber');
    if(number<0)return null;
    const rows=[...grid.querySelectorAll('.k-grid-content tbody > tr[data-uid]')]
      .filter(tr=>visible(tr)&&text(tr.children[number])===query.identifier);
    if(rows.length!==1)return null;
    const row=rows[0],proof=JSON.stringify([...row.children].map(text));
    return ilCompletedSearch.rows.get(query.identifier)===proof?row:null;
  }
  function ilObserveDetailClick(query, row, button, allowance) {
    // A finished same-origin detail response is stronger evidence than an
    // empty dialog. Resource Timing does not expose requests still in flight.
    const retryableStatuses = new Set([408, 500, 502, 504]);
    const deadline = Date.now() + allowance;
    let observer, timer, started, responses = 0, retried = false, stopped = false;
    const event = (outcome, fields = {}) => {
      for (const scope of wfcActive.values()) {
        wfcEvent(scope, "illinois.detail-request", outcome, fields);
      }
    };
    const retry = () => {
      if (stopped || retried || responses !== 1 || Date.now() + 4000 >= deadline
          || ilSelectedVisibleRow(query) !== row || button.disabled || !visible(button)
          || button.getAttribute("aria-disabled") === "true"
          || visible(document.querySelector("#KendoWindowLevel1"))
          || [...document.querySelectorAll("#main_screen .k-loading-mask")].some(visible)
          || ![...document.querySelectorAll("button")].some(el => text(el) === "Search" && visible(el) && !el.disabled)) return;
      retried = true;
      event("same-row-retry");
      button.click();
    };
    const observe = entries => {
      for (const entry of entries.getEntries()) {
        if (entry.startTime < started || entry.initiatorType !== "xmlhttprequest") continue;
        let source;
        try { source = new URL(entry.name); } catch { continue; }
        if (source.origin !== location.origin || source.pathname !== "/RegistrationSearch/Details") continue;
        responses++;
        event("response-finished", {http_status: entry.responseStatus, response_ms: Math.round(entry.duration)});
        if (responses === 1 && retryableStatuses.has(entry.responseStatus)) timer = setTimeout(retry, 250);
      }
    };
    return {
      click() {
        if (typeof PerformanceObserver === "function" && typeof globalThis.performance?.now === "function") {
          try {
            started = performance.now();
            observer = new PerformanceObserver(observe);
            observer.observe({type:"resource"});
          } catch { /* Older browsers keep the existing behavior. */ }
        }
        button.click();
        event("clicked", {
          loading_visible: [...document.querySelectorAll("#main_screen .k-loading-mask")].some(visible),
        });
      },
      stop() {
        stopped = true;
        clearTimeout(timer);
        observer?.disconnect();
        event("stopped", {completed_responses:responses, retried});
      },
    };
  }

  async function ilOpenSelectedDetail(query,tr,trace) {
    const buttons=[...tr.querySelectorAll('button[title="View Details"]')].filter(el=>visible(el)&&!el.disabled);
    if(buttons.length!==1)throw new Error('REGISTRY_RESULTS_INCOMPLETE');
    const readDetail=()=>{const d=document.querySelector('#KendoWindowLevel1');return visible(d)
      &&[...d.querySelectorAll('h4')].some(el=>text(el)==='CO Number: '+query.identifier)
      &&document.readyState==='complete'&&d.querySelector('#DetailsTabStrip')
      &&![...d.querySelectorAll('[aria-busy="true"],.k-loading-mask,.k-loading-image')].some(visible)
      &&/Registration Date:/.test(d.innerText)&&/Status:\s*\S/.test(d.innerText)&&d.innerText;};
    const detailAllowance = 25000;
    const observation = ilObserveDetailClick(query,tr,buttons[0],detailAllowance);
    try {
      const body=await wfcAwait("content:ilOpenSelectedDetail:141:17",()=>(wait(readDetail,detailAllowance,{action:observation.click,trace})));
      return {query,complete:true,body};
    } catch {
      const d=document.querySelector('#KendoWindowLevel1');
      throw new Error(!visible(d)?'NY_CONNECTOR_IL_DETAIL_NOT_OPENED':!text(d)?'NY_CONNECTOR_IL_DETAIL_BLANK':readDetail()?'NY_CONNECTOR_IL_DETAIL_RESPONSE_TIMEOUT':'NY_CONNECTOR_IL_DETAIL_IDENTITY_INCOMPLETE');
    } finally {
      observation.stop();
    }
  }
  async function ilReturnToSearch() {
    const dialog = document.querySelector('#KendoWindowLevel1');
    if (!visible(dialog)) return;
    const controls = [...dialog.parentElement.querySelectorAll('button[aria-label="Close"], a[aria-label="Close"]')]
      .filter(control => visible(control) && !control.disabled);
    if (controls.length !== 1) throw new Error('NY_CONNECTOR_IL_DETAIL_NOT_CLOSED');
    try {
      await wait(() => !visible(document.querySelector('#KendoWindowLevel1')), 1500,
        {action: () => controls[0].click()});
    } catch {
      throw new Error('NY_CONNECTOR_IL_DETAIL_NOT_CLOSED');
    }
  }
  async function illinois(query, trace = () => {}, formWaitMs = 45000) {
    const inputs = key => document.querySelector(`input[data-val-property-name="${key}"]`);
    const phase = name => (event, elapsed_ms) => trace({phase:name, event, elapsed_ms,
      visibility:document.visibilityState || "unknown"});
    await ilReturnToSearch();
    if(query.identifier) {
      const existing=ilSelectedVisibleRow(query);
      if(existing)return ilOpenSelectedDetail(query,existing,phase('detail'));
    }
    ilCompletedSearch=null;
    const searchButton = () => [...document.querySelectorAll("button")].find(el => text(el) === "Search" && visible(el));
    const verificationPending = () => [...document.querySelectorAll("button")].some(el => text(el) === "Search" && !visible(el))
      && !!document.querySelector('div[id^="recaptcha_"]');
    let button;
    ilObserveReadiness('entered', formWaitMs);
    try {
      button = await wfcAwait("content:illinois:162:15",()=>(wait(() => {
        const b=searchButton();
        if (b && !b.disabled) return b;
        // Hand the actual hidden verification form to the owned-tab visibility
        // recovery immediately. The widget can arrive after the first DOM
        // inspection; do not spend most of Sales waiting in a hidden tab.
        if (formWaitMs === 0 && verificationPending())
          throw new Error("NY_CONNECTOR_IL_VERIFICATION_PENDING");
        return false;
      }, formWaitMs === 0 ? 45000 : verificationPending() ? formWaitMs : 45000, {trace:phase("form")})));
      ilObserveReadiness('ready', formWaitMs);
    } catch {
      ilObserveReadiness('failed', formWaitMs);
      // Illinois deliberately hides all Kendo buttons until its own
      // verification callback succeeds. Observe only public DOM presence;
      // never read verification values or enable/click a hidden control.
      if (verificationPending())
        throw new Error("NY_CONNECTOR_IL_VERIFICATION_PENDING");
      const b = searchButton();
      throw new Error(!b ? "NY_CONNECTOR_IL_FORM_MISSING" : b.disabled ? "NY_CONNECTOR_IL_FORM_DISABLED" : "NY_CONNECTOR_IL_FORM_READY_TIMEOUT");
    }
    for (const key of ["Name","Address","City","StateCode","Zip","County","FEIN","FileNumber"]) set(inputs(key), "");
    const field = query.ein ? "FEIN" : query.identifier ? "FileNumber" : "Name";
    const value = query.ein || query.identifier || query.orgName;
    set(inputs(field), value);
    // Use the normal Search button only after the page enables it. Verification
    // cookies/tokens and Kendo's internal data API are never read or forwarded.
    const grid = document.querySelector('.k-grid[id^="CharitiesPublicSearch_"]');
    if (!grid) throw new Error("REGISTRY_GRID_CHANGED");
    async function changed(action) {
      let rendered = false, loadingSeen = false;
      const loading = () => [...grid.querySelectorAll(".k-loading-mask")].some(visible);
      await wfcAwait("content:changed:192:6",()=>(wait(() => {
        if (loading()) { loadingSeen = true; return false; }
        return (rendered || loadingSeen) && !!grid.querySelector(".k-pager-info");
      }, 35000, {root:grid, action, settle:300, trace:phase("results"), relevant:list => {
        // Kendo can reuse the same empty grid and toggle only loading styles.
        // Observe that cycle as well as result rendering, never accept the
        // initial empty grid merely because its pager is already present.
        const isLoading = loading();
        loadingSeen ||= isLoading;
        const contentChanged = list.some(m => ["childList", "characterData"].includes(m.type)
          && (m.target.nodeType === 1 ? m.target : m.target.parentElement)?.closest(".k-grid-content, .k-pager-info, .k-pager-numbers"));
        rendered ||= contentChanged;
        // Attribute-only loading transitions matter; unrelated row styling
        // must not continually restart the response-settling period.
        const loadingChanged = list.some(m => {
          const el = m.target.nodeType === 1 ? m.target : m.target.parentElement;
          return el?.closest(".k-loading-mask") || m.type === "childList" &&
            [...m.addedNodes, ...m.removedNodes].some(n => n.nodeType === 1 && (n.matches(".k-loading-mask") || n.querySelector(".k-loading-mask")));
        });
        return contentChanged || loadingChanged || isLoading;
      }})));
    }
    await wfcAwait("content:illinois:214:4",()=>(changed(() => button.click())));
    // A new public Search retains the preceding query's page index.
    // Restore page1 through its visible numbered control before collecting.
    const beforeReset = text(grid.querySelector('.k-pager-info'));
    const resetRange = beforeReset.match(/^(\d+)\s*-\s*\d+\s+of\s+([\d,]+)\s+items$/i);
    if (resetRange && Number(resetRange[1]) > 1) {
      const countBefore = Number(resetRange[2].replaceAll(',', ''));
      if (countBefore > 1000) throw new Error('REGISTRY_RESULT_LIMIT');
      const first = [...grid.querySelectorAll('.k-pager-numbers button')]
        .find(el => visible(el) && text(el) === '1' && !el.disabled && el.getAttribute('aria-disabled') !== 'true');
      if (!first) throw new Error('REGISTRY_PAGINATION_INCOMPLETE');
      await wfcAwait("content:illinois:225:6",()=>(changed(() => first.click())));
      const restored = text(grid.querySelector('.k-pager-info')).match(/^1\s*-\s*\d+\s+of\s+([\d,]+)\s+items$/i);
      if (!restored) throw new Error('REGISTRY_PAGINATION_INCOMPLETE');
      if (Number(restored[1].replaceAll(',', '')) !== countBefore) throw new Error('REGISTRY_TOTAL_CHANGED');
    }

    // Use the registry's visible page-size menu to reduce long fallback scans.
    // This is the same public control a reviewer uses, not Kendo's data API.
    const initialInfo = text(grid.querySelector('.k-pager-info'));
    const initialCount = Number(initialInfo.match(/of\s+([\d,]+)\s+items/i)?.[1]?.replaceAll(',', '') || 0);
    if (initialCount > 1000) throw new Error('REGISTRY_RESULT_LIMIT');
    const pageSize = grid.querySelector('[role="combobox"][aria-label="Page sizes drop down"]');
    if (initialCount > 10 && pageSize && text(pageSize).replace(/\u200b/g, '') !== '100') {
      pageSize.click();
      const listId = pageSize.getAttribute('aria-controls');
      const option = await wfcAwait("content:illinois:240:21",()=>(wait(() => {
        const list = listId && document.getElementById(listId);
        return list && [...list.querySelectorAll('[role="option"]')].find(el => visible(el) && text(el).replace(/\u200b/g, '') === '100');
      }, 5000, {trace:phase("page-size")})));
      await wfcAwait("content:illinois:244:6",()=>(changed(() => option.click())));
      if (!/^1\s*-\s*\d+\s+of\s+[\d,]+\s+items$/i.test(text(grid.querySelector('.k-pager-info'))))
        throw new Error('REGISTRY_PAGINATION_INCOMPLETE');
      const resizedCount = Number(text(grid.querySelector('.k-pager-info')).match(/of\s+([\d,]+)\s+items/i)?.[1]?.replaceAll(',', '') || 0);
      if (resizedCount !== initialCount) throw new Error('REGISTRY_TOTAL_CHANGED');
    }
    const collected = [];
    let total = null;
    for (let page=0; page<100; page++) {
      const info = text(grid.querySelector(".k-pager-info"));
      const match = info.match(/(?:of\s+([\d,]+)\s+items)|(?:^No items to display$)/i);
      if (!match) throw new Error("REGISTRY_TOTAL_CHANGED");
      const count = match[1] ? Number(match[1].replaceAll(",","")) : 0;
      if (count > 1000) throw new Error("REGISTRY_RESULT_LIMIT");
      if (total !== null && total !== count) throw new Error("REGISTRY_TOTAL_CHANGED");
      total = count;
      const headers = [...grid.querySelectorAll(".k-grid-header thead th")].map(h=>h.dataset.field);
      const pageRows = [...grid.querySelectorAll(".k-grid-content tbody > tr[data-uid]")];
      for (const tr of pageRows) {
        const cells = [...tr.children], val = key => text(cells[headers.indexOf(key)]);
        const row = {name:val("Name"), identifier:val("FileNumber"), street:val("Street1"), region:val("State"), postal_code:val("PostalCode"), location:[val("City"),val("State")].filter(Boolean).join(", "), detail_key:""};
        if (query.identifier && row.identifier === query.identifier) {
          return ilOpenSelectedDetail(query,tr,phase('detail'));
        }
        collected.push(row);
      }
      if (collected.length === total) break;
      const next = grid.querySelector('button[aria-label="Go to the next page"]');
      if (!next || next.getAttribute("aria-disabled") === "true") throw new Error("REGISTRY_PAGINATION_INCOMPLETE");
      await wfcAwait("content:illinois:273:6",()=>(changed(() => next.click())));
    }
    if (query.identifier || collected.length !== total) throw new Error("REGISTRY_RESULTS_INCOMPLETE");
    const currentRows=[...grid.querySelectorAll('.k-grid-content tbody > tr[data-uid]')];
    const currentHeaders=[...grid.querySelectorAll('.k-grid-header thead th')].map(h=>h.dataset.field);
    const numberIndex=currentHeaders.indexOf('FileNumber');
    const observed=new Map();
    for(const row of currentRows) {
      const identifier=text(row.children[numberIndex]);
      if(observed.has(identifier))observed.set(identifier,null);
      else observed.set(identifier,JSON.stringify([...row.children].map(text)));
    }
    ilCompletedSearch={inputs:JSON.stringify(ilSearchInputs()),rows:observed};
    return {query, complete:true, total, rows:collected};
  }
  // 29.2 candidate collector. The approved manifest does not activate Nevada.
  // It uses the same DOM observer as IL: no hidden application data, registry
  // requests, verification tokens, or status/identity decisions in the browser.
  let nvLastSearch = null;
  let nvRequireNewGrid = false;
  let nvLastSearchMode = 'STARTS_WITH';
  const nvObserved = new Map();
  let nvDiagnosticId=null;
  const nvTrace = (phase, detail={}) => {
    console.info('CharityClarity NV collector', JSON.stringify({phase,...detail}));
    if(!nvDiagnosticId)return;
    // Public phase/timing only; never transmit names, page HTML or session data.
    const sample={phase,visibility:document.visibilityState};
    for(const key of ['page','pages','rows','total','on_search'])
      if(typeof detail[key]==='boolean' || Number.isFinite(detail[key]))sample[key]=detail[key];
    try {chrome.runtime.sendMessage({action:'nv-diagnostic',id:nvDiagnosticId,nv_diagnostic:sample})?.catch(()=>{});}
    catch { /* Diagnostics cannot change lookup behavior. */ }
  };
  const nvSearchHeaders = ["Entity Name", "NV Business Id #", "Entity No.", "Entity Type", "Registered Agent Name", "Formation Date", "Status"];
  const nvFilingHeaders = ["Filed Date", "Effective Date", "Filing Number", "Filing Type", "Source", "No. of Pages"];
  function nvFilingSchema() {
    const tables=[...document.querySelectorAll('casex-data-table')].filter(el=>[...el.querySelectorAll('h4')].some(h=>text(h)==='Filing History Details'));
    if(tables.length!==1)throw new Error('REGISTRY_NV_TABLE_INCOMPLETE');
    const headers=[...tables[0].querySelectorAll('[role="columnheader"]')].map(el=>el.getAttribute('aria-label'));
    if(JSON.stringify(headers)!==JSON.stringify(nvFilingHeaders)
      && JSON.stringify(headers)!==JSON.stringify(nvFilingHeaders.filter(h=>h!=='Source')))
      throw new Error('REGISTRY_NV_COLUMNS_CHANGED');
    return headers;
  }
  function nvSearchModeSelected(mode) {
    const label = mode === 'EXACT_MATCH' ? 'Exact Match' : 'Starts With';
    return [...document.querySelectorAll('[role="combobox"]')].some(el => {
      if (text(el).startsWith(label)) return true;
      // ORION can restore the selected public choice using its enum label.
      // Require that choice's DOM identity as well as the displayed label;
      // a partial control or another search mode is not a ready Starts With.
      const selected = el.querySelector?.('.choices__list--single [data-item][aria-selected="true"]');
      return new RegExp('^'+mode+'(?:\\s|$)').test(text(el))
        && selected?.getAttribute('data-value') === mode
        && !!selected.querySelector(`button[aria-label="Remove item: '${mode}'"]`);
    });
  }
  const nvStartsWithSelected = () => nvSearchModeSelected('STARTS_WITH');
  async function nvSelectSearchMode(mode, deadline) {
    if (!['STARTS_WITH','EXACT_MATCH'].includes(mode)) throw new Error('REGISTRY_COMMAND_INVALID');
    if (nvSearchModeSelected(mode)) return;
    const combos=[...document.querySelectorAll('[role="combobox"]')].filter(el=>el.querySelector('select[name="data[searchType]"]'));
    if (combos.length!==1) throw new Error('REGISTRY_NV_FORM_CHANGED');
    const currentOption=()=>{
      const current=[...document.querySelectorAll('[role="combobox"]')].filter(el=>el.isConnected && el.querySelector('select[name="data[searchType]"]'));
      if(current.length!==1)return null;
      const label=mode==='EXACT_MATCH'?'Exact Match':'Starts With';
      const options=[...current[0].querySelectorAll('[role="option"]')].filter(el=>el.getAttribute('data-value')===mode
        && (el.textContent||'').replace(/\s+/g,' ').trim()===label && el.getAttribute('aria-disabled')!=='true');
      return options.length===1?options[0]:null;
    };
    const option=await wfcAwait("content:nvSelectSearchMode:327:17",()=>(wait(()=>{
      return currentOption();
    },Math.max(1,Math.min(3000,deadline-Date.now()))).catch(error=>{
      if(error.message==='REGISTRY_RESPONSE_INCOMPLETE')throw new Error('REGISTRY_NV_MODE_MENU_INCOMPLETE');
      throw error;
    })));
    // The ordinary public choice is present in the collapsed dropdown's DOM.
    // Choices selects on mousedown; opening its animated menu is unnecessary.
    // A subsequent click can reopen that menu after selection and race the
    // next search. Select the labelled option once and verify the rendered
    // value. No Choices instance, application state or private API is used.
    await wfcAwait("content:nvSelectSearchMode:341:4",()=>(wait(()=>nvSearchModeSelected(mode),Math.max(1,Math.min(3000,deadline-Date.now())),{action:()=>{
      const fresh=currentOption();
      if(!fresh)return;
      fresh.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true,button:0,view:window}));
    }}).catch(error=>{
      if(error.message==='REGISTRY_RESPONSE_INCOMPLETE')throw new Error('REGISTRY_NV_MODE_NOT_SELECTED');
      throw error;
    })));
    nvTrace('mode-selected',{mode});
  }
  async function nvInputSettle() {
    // Keep the existing 200 ms input stability check off hidden-tab timers.
    // Only the active owned NV command can obtain this worker clock pulse.
    if(!nvDiagnosticId) return new Promise(resolve=>setTimeout(resolve,200));
    const reply=await chrome.runtime.sendMessage({action:'nv-input-settle',id:nvDiagnosticId});
    if(reply?.ok!==true)throw new Error('REGISTRY_NV_INPUT_SETTLE_UNAVAILABLE');
  }
  function nvPublicRow(cells) {
    const [name,businessId,entity_number,entity_type,,,raw_status] = cells;
    const missingId = businessId === '' && /^E\d{7,14}-\d$/.test(entity_number)
      && (!!entity_type || !!raw_status);
    // ORION's completed grid can omit the type of an issued charity record.
    // Preserve it as unclassified search evidence only; the master must read
    // the same observed detail and verify its type before interpreting status.
    const missingType = entity_type === '' && /^NV\d+$/.test(businessId) && !!raw_status
      && /^(?:E\d{7,14}-\d|C\d{1,10}-\d{4})$/.test(entity_number);
    const identifier = missingId ? entity_number : businessId;
    const identified = /^NV\d+$/.test(businessId) && !!entity_type
      || /^(?:NR|C)\d{8}-\d+$/.test(businessId) && entity_number === businessId && (entity_type === '' || entity_type === 'Name Reservation') || missingId || missingType;
    // A completed ORION row can have an explicitly blank Status cell. An
    // issued NV identity and entity type still let the master reject an
    // unrelated company or inspect a matching detail; the blank is no status.
    if (!name || !identified || !raw_status && !(/^NV\d+$/.test(businessId) && !!entity_type))
      throw new Error('REGISTRY_NV_RESULTS_INCOMPLETE');
    return {name,identifier,entity_type,raw_status,
      ...(missingId ? {entity_number,business_identifier_missing:true} : missingType ? {entity_number} : {})};
  }
  function nvTable(title, headers) {
    const tables = [...document.querySelectorAll('casex-data-table')].filter(el =>
      [...el.querySelectorAll('h4')].some(h => text(h) === title));
    if (tables.length !== 1) throw new Error("REGISTRY_NV_TABLE_INCOMPLETE");
    const table = tables[0], grid = table.querySelector('[role="grid"]');
    if (!grid || JSON.stringify([...grid.querySelectorAll('[role="columnheader"]')].map(el => el.getAttribute('aria-label'))) !== JSON.stringify(headers))
      throw new Error("REGISTRY_NV_COLUMNS_CHANGED");
    return {table, grid};
  }
  function nvPage(title, headers, narrowingSeed=false) {
    const {table, grid} = nvTable(title, headers);
    const rows = [...grid.querySelectorAll('tbody > tr[role="row"]')].filter(tr => tr.querySelector('[role="gridcell"]'));
    const values = rows.map(tr => {
      const cells = [...tr.querySelectorAll('[role="gridcell"]')];
      if (cells.length !== headers.length) throw new Error("REGISTRY_NV_ROW_CHANGED");
      return cells.map(cell => text(cell.querySelector('.casex-grid-responsive-data') || cell).replace(/^:\s*/, ''));
    });
    // A settled public history can contain an unlabelled legacy filing (e.g.
    // a dated, numbered Walk-in filing with a page count). Preserve that row
    // with its blank type; do not invent a CSR or reject the other explicit
    // CSR rows. Placeholder rows still lack the required filing identity.
    if (title === 'Filing History Details' && values.some(cells => !cells[0] || !cells[2]
        || !cells[3] && (!/^\d+$/.test(cells[headers.indexOf('No. of Pages')])
          || (headers.indexOf('Source')>=0 ? !cells[headers.indexOf('Source')]
            : headers.length!==5 || !/^\d{2}\/\d{2}\/\d{4}$/.test(cells[0])
              || !/^\d{2}\/\d{2}\/\d{4}$/.test(cells[1])
              || !/^[A-Za-z0-9-]+$/.test(cells[2]) || !/^[1-9]\d*$/.test(cells[4])))))
      throw new Error('REGISTRY_NV_FILINGS_INCOMPLETE');
    if (!rows.length) {
      if (!grid.querySelector('.k-grid-norecords') || grid.getAttribute('aria-rowcount') !== '1' || table.querySelector('kendo-datapager'))
        throw new Error("REGISTRY_NV_EMPTY_INCOMPLETE");
      return {table, rows, values, total:0, page:1, pages:1};
    }
    const info = text(table.querySelector('kendo-datapager-info')).match(/^(\d+)\s*-\s*(\d+) of (\d+) items$/);
    const pager = table.querySelector('kendo-datapager');
    const pages = pager?.getAttribute('aria-label')?.match(/^Page (\d+) of (\d+)$/);
    // The public five-column exemption view can publish one complete row
    // while its disabled pager reports zero. Accept only that exact settled
    // structural contract; never reinterpret search results or partial pages.
    const navLabels=['Go to the first page','Go to the previous page','Go to the next page','Go to the last page'];
    const loneExemption=title==='Filing History Details' && headers.length===5
      && headers[4]==='No. of Pages' && values.length===1
      && /^\d{2}\/\d{2}\/\d{4}$/.test(values[0][0]) && /^\d{2}\/\d{2}\/\d{4}$/.test(values[0][1])
      && /^\d+$/.test(values[0][2]) && values[0][3]==='Exemption to Charitable Solicitation Statement'
      && /^[1-9]\d*$/.test(values[0][4]) && grid.getAttribute('aria-rowcount')==='2'
      && info && info.slice(1).every(v=>v==='0') && pages && pages[1]==='1' && pages[2]==='0'
      && navLabels.every(label=>{const buttons=[...table.querySelectorAll('button[aria-label]')].filter(b=>b.getAttribute('aria-label')===label);return buttons.length===1&&buttons[0].disabled&&buttons[0].getAttribute('aria-disabled')==='true';})
      && ![...document.querySelectorAll('.app-loader-pane .circle-loader')].some(visible);
    if(loneExemption)return {table,rows,values,total:1,page:1,pages:1,source_pager:'zero-count-single-exemption'};
    // This first page only authorizes the already approved Exact Match step.
    // It never enters pagination or becomes complete broad-search evidence.
    const seed=title==='Search Results'&&narrowingSeed&&info&&pages
      &&Number(info[1])===1&&Number(pages[1])===1&&rows.length>0&&rows.length<=100
      &&Number(info[2])===rows.length&&Number(info[3])>20
      &&Number.isSafeInteger(Number(info[3]))&&Number(info[3])<=2147483647
      &&Number(pages[2])===Math.ceil(Number(info[3])/rows.length);
    const maximum = title === 'Search Results' ? (seed?2147483647:10000) : 500;
    const mismatch = !info ? 'pager_range_missing' : !pages ? 'pager_page_missing'
      : Number(info[2])-Number(info[1])+1 !== rows.length ? 'visible_range_mismatch'
      : Number(info[3]) < rows.length ? 'total_below_visible' : Number(info[3]) > maximum ? 'total_over_limit' : null;
    if (mismatch) throw Object.assign(new Error('REGISTRY_NV_PAGINATION_INCOMPLETE'), {
      nvGridContract:{reason:mismatch,rows:rows.length,maximum,
        ...(info?{first:Number(info[1]),last:Number(info[2]),total:Number(info[3])}:{}),
        ...(pages?{page:Number(pages[1]),pages:Number(pages[2])}:{})}
    });
    return {table, rows, values, total:Number(info[3]), page:Number(pages[1]), pages:Number(pages[2])};
  }
  async function nvChanged(action, read, deadline, {requireLoading=false, previous=null, retryNotStarted=null, settle=200, pendingGraceMs=0, validateSearch=null, searchResponse=false, signal=null}={}) {
    let loadingSeen = false, lastParseError = '', lastGridContract = null, retryTimer;
    const responseBudget=searchResponse?20000:35000;
    const responseEnd = Math.min(deadline, Date.now()+responseBudget+pendingGraceMs);
    const loading = () => [...document.querySelectorAll('.app-loader-pane .circle-loader')].some(visible);
    const start = () => {
      action();
      // A fresh ORION form can redraw without submitting the first Search.
      // Retry that read-only action once, only if no loading cycle has begun.
      // Keep observing throughout; never restart a pending request or its budget.
      if (requireLoading && retryNotStarted) retryTimer = setTimeout(() => {
        if (Date.now() >= deadline || loadingSeen || loading()) return;
        try { retryNotStarted(); } catch (error) { lastParseError=error.message; }
      }, Math.min(3000, Math.max(1, deadline-Date.now())));
    };
    const ready = () => {
      validateSearch?.();
      loadingSeen ||= loading();
      if (loading() || requireLoading && !loadingSeen) return false;
      try {
        const value = read(); lastParseError = ''; lastGridContract = null;
        if (!value || previous !== null && JSON.stringify(value.values) === previous) return false;
        return value;
      } catch (error) { lastParseError = error.message; lastGridContract = error.nvGridContract || null; return false; } // Partial renders are not completed responses.
    };
    const relevant = mutations => {
      validateSearch?.();
      loadingSeen ||= loading() || mutations.some(m => [...m.addedNodes].some(n => n.nodeType === 1
        && (n.matches?.('.circle-loader, .app-loader-pane') || n.querySelector?.('.circle-loader'))));
      return mutations.some(m => {
        const el = m.target.nodeType === 1 ? m.target : m.target.parentElement;
        return el?.closest?.('casex-data-table, .app-loader-pane') || [...m.addedNodes, ...m.removedNodes].some(n => n.nodeType === 1
          && (n.matches?.('.circle-loader, .app-loader-pane, casex-data-table') || n.querySelector?.('.circle-loader, casex-data-table')));
      });
    };
    try {
      try { return await wfcAwait("content:nvChanged:439:19",()=>(wait(ready,Math.max(1,Math.min(responseBudget,deadline-Date.now())),{action:start,settle,relevant,signal}))); }
      catch (error) {
        // Only a search that is visibly still loading receives this margin.
        // Observe the same request; do not click again, reset its deadline,
        // extend Sales, or add time to paging and other registry operations.
        if (error.message !== 'REGISTRY_RESPONSE_INCOMPLETE' || !pendingGraceMs
            || !loadingSeen || !loading() || Date.now() >= responseEnd) throw error;
        nvTrace('search-response-grace',{remaining_ms:responseEnd-Date.now()});
        return await wfcAwait("content:nvChanged:447:15",()=>(wait(ready,responseEnd-Date.now(),{settle,relevant,signal})));
      }
    } catch (error) {
      if (error.message !== 'REGISTRY_RESPONSE_INCOMPLETE') throw error;
      const failure = new Error(lastParseError || (searchResponse && loadingSeen ? 'REGISTRY_NV_SEARCH_RESPONSE_TIMEOUT'
        : requireLoading && !loadingSeen ? 'REGISTRY_NV_SEARCH_NOT_STARTED'
        : loading() ? 'REGISTRY_NV_RESPONSE_PENDING' : 'REGISTRY_NV_RESPONSE_INCOMPLETE'));
      if (lastGridContract) failure.nvGridContract = lastGridContract;
      throw failure;
    } finally { clearTimeout(retryTimer); }
  }
  async function nvPages(title, headers, deadline, first) {
    let page = first || nvPage(title, headers);
    if (page.page !== 1) throw new Error("REGISTRY_NV_PAGINATION_INCOMPLETE");
    const total = page.total, collected = [];
    const maximumPages = title === 'Search Results' ? 400 : 20;
    for (let expected=1; expected<=maximumPages; expected++) {
      if (Date.now() >= deadline || page.total !== total || page.page !== expected) throw new Error("REGISTRY_NV_PAGINATION_INCOMPLETE");
      for (let i=0;i<page.values.length;i++) collected.push({cells:page.values[i], node:page.rows[i], page:expected});
      if (expected<=2 || expected===page.pages) nvTrace('page-collected',{page:expected,pages:page.pages,rows:collected.length,total});
      if (collected.length === total && page.page === page.pages) return collected;
      const next = page.table.querySelector('button[aria-label="Go to the next page"]');
      if (collected.length >= total || !next || next.disabled || next.getAttribute('aria-disabled') === 'true')
        throw new Error("REGISTRY_NV_PAGINATION_INCOMPLETE");
      page = await wfcAwait("content:nvPages:468:13",()=>(nvChanged(() => next.click(), () => {
        const value=nvPage(title,headers);
        if(value.page!==expected+1 || value.total!==total)throw new Error('REGISTRY_NV_PAGINATION_INCOMPLETE');
        if(title==='Search Results')value.values.forEach(nvPublicRow);
        if(title==='Filing History Details') {
          // ORION updates the pager before replacing all filing rows. An old
          // row on the next page must keep waiting, rather than produce a
          // repeated filing that the master correctly rejects as incomplete.
          const seen=new Set(collected.map(row=>row.cells[2]));
          const nextIds=value.values.map(cells=>cells[2]);
          if(nextIds.some(id=>seen.has(id)) || new Set(nextIds).size!==nextIds.length)
            throw new Error('REGISTRY_NV_FILINGS_INCOMPLETE');
        }
        return value;
      }, deadline, {previous:JSON.stringify(page.values),settle:0})));
    }
    throw new Error("REGISTRY_NV_PAGINATION_INCOMPLETE");
  }
  async function nvExpandSearchPage(page, deadline, title='Search Results', headers=nvSearchHeaders) {
    if (page.pages <= 1) return page;
    const selector = 'kendo-datapager [role="combobox"][aria-label="items per page"]';
    const combo = page.table.querySelector(selector);
    if (!combo || !visible(combo)) return page;
    const size = Number(text(combo.querySelector('.k-input-value-text')));
    const wanted = page.total <= 50 ? 50 : 100;
    if (!(title==='Filing History Details' ? [10,25,50,100] : [25,50,100]).includes(size)) throw new Error('REGISTRY_NV_PAGE_SIZE_INCOMPLETE');
    if (size >= wanted) return page;
    // ORION's 25-row pager has returned fewer final-page rows than its total.
    // Use its ordinary larger-page control, then still require every reported
    // row. Never reinterpret a short page as a complete negative search.
    const option = await wfcAwait("content:nvExpandSearchPage:498:19",()=>(wait(() => {
      const listId = combo.getAttribute('aria-controls');
      const list = listId && document.getElementById(listId);
      if (!list || !visible(list) || list.getAttribute('role') !== 'listbox') return false;
      const matches = [...list.querySelectorAll('[role="option"]')].filter(el => text(el) === String(wanted) && visible(el));
      return matches.length === 1 && matches[0];
    },Math.max(1,Math.min(3000,deadline-Date.now())),{action:()=>combo.click()}).catch(error=>{
      if(error.message==='REGISTRY_RESPONSE_INCOMPLETE')throw new Error('REGISTRY_NV_PAGE_SIZE_MENU_INCOMPLETE');
      throw error;
    })));
    return nvChanged(()=>option.click(),()=>{
      const fresh=nvPage(title,headers), current=fresh.table.querySelector(selector);
      if (!current || Number(text(current.querySelector('.k-input-value-text'))) !== wanted
          || fresh.total !== page.total || fresh.page !== 1 || fresh.pages !== Math.ceil(page.total/wanted)
          || fresh.values.length !== Math.min(wanted,page.total)) return false;
      return fresh;
    },deadline,{previous:JSON.stringify(page.values)});
  }
  async function nvReturnSearch(deadline) {
    const onSearch=()=>location.hash.includes('screen=external-GenericFilingsSearch&tabRoute=business');
    if (!onSearch()) {
      const reservation=location.hash.includes('screen=NameReservationDetails&');
      if (!reservation&&!location.hash.includes('screen=Manage-Business&')) throw new Error('REGISTRY_WRONG_ORIGIN');
      // The ordinary results return preserves the mounted Business form.
      // Return To Search resets ORION's whole search screen, including its
      // loader and asynchronous search-type hydration, for every new alias.
      // A fresh query below still clears all filters and requires its own
      // completed response; restored rows cannot establish a new result.
      const available=[...document.querySelectorAll('button')].filter(el=>visible(el)&&!el.disabled);
      const restored=reservation?[]:available.filter(el=>text(el)==='Return To Results');
      const buttons=restored.length?restored:available.filter(el=>text(el)===(reservation?'Back':'Return To Search'));
      if (buttons.length!==1) throw new Error('REGISTRY_NV_RETURN_SEARCH_MISSING');
      // Follow the public app's own reset/navigation action. Assigning a hash
      // alone can retain a partially restored search form after a detail.
      await wfcAwait("content:nvReturnSearch:532:6",()=>(wait(()=>onSearch()&&registryDocumentReady(),Math.max(1,deadline-Date.now()),{action:()=>buttons[0].click()}).catch(error=>{
        if(error.message==='REGISTRY_RESPONSE_INCOMPLETE')throw new Error('REGISTRY_NV_RETURN_READY_TIMEOUT');
        throw error;
      })));
    } else await wfcAwait("content:nvReturnSearch:536:11",()=>(wait(()=>registryDocumentReady(),Math.max(1,deadline-Date.now())).catch(error=>{
      if(error.message==='REGISTRY_RESPONSE_INCOMPLETE')throw new Error('REGISTRY_NV_RETURN_READY_TIMEOUT');
      throw error;
    })));
    return {ok:true};
  }
  async function nvRequestWatch(name,mode,deadline,businessId='') {
    const state={ready:false,started:false,finished:false,http_status:null,stop:()=>{}};
    if(typeof window.postMessage!=='function')return state;
    const id=crypto.randomUUID(),channel='cc-nv-search-http-v1';let timer,resolveReady;
    const ready=new Promise(resolve=>{resolveReady=resolve;});
    const receive=event=>{
      const m=event.data;
      if(event.source!==window||event.origin!==location.origin||m?.channel!==channel||m.direction!=='response'||m.id!==id)return;
      if(m.phase==='ready'){state.ready=true;clearTimeout(timer);resolveReady();}
      else if(m.phase==='unavailable'){clearTimeout(timer);resolveReady();}
      else if(state.ready&&m.phase==='started'){state.started=true;nvTrace('http-search-started');}
      else if(state.ready&&state.started&&m.phase==='headers'&&Number.isInteger(m.http_status)){
        state.headers=m.http_status;nvTrace('response-headers',{http_status:m.http_status});
      }
      else if(state.ready&&state.started&&['load','error','abort','timeout'].includes(m.phase)){
        state.terminal=m.phase;nvTrace('response-'+m.phase);
      }
      else if(state.ready&&state.started&&m.phase==='finished' &&Number.isInteger(m.http_status)&&m.http_status>=0&&m.http_status<=599){
        state.finished=true;state.http_status=m.http_status;nvTrace('http-search-finished',{http_status:m.http_status});
      }
    };
    window.addEventListener('message',receive);
    state.stop=()=>{clearTimeout(timer);window.removeEventListener('message',receive);
      try{window.postMessage({channel,direction:'request',id,operation:'stop'},location.origin);}catch{}};
    timer=setTimeout(resolveReady,Math.max(1,Math.min(1000,deadline-Date.now())));
    try{window.postMessage({channel,direction:'request',id,operation:'watch',name,mode,...(businessId ? {business_id:businessId} : {}),budget_ms:Math.max(1,deadline-Date.now())},location.origin);}catch{state.stop();return state;}
    await ready;if(!state.ready)state.stop();return state;
  }
  async function nvSearch(query, deadline, replay = null) {
    if (query?.state !== 'NV' || query.operation !== 'search' || typeof query.name !== 'string' || !query.name.trim() || query.name.length > 500
        || !(['name,operation,state','exact_above,name,operation,state'].includes(Object.keys(query).sort().join(',')))
        || Object.hasOwn(query,'exact_above')&&query.exact_above!==20) throw new Error("REGISTRY_COMMAND_INVALID");
    nvTrace('search-started',{name:query.name});
    const business = [...document.querySelectorAll('[role="tab"]')].find(el => text(el) === 'Business');
    if (business?.getAttribute('aria-selected') !== 'true' || !location.hash.includes('screen=external-GenericFilingsSearch&tabRoute=business'))
      throw new Error("REGISTRY_WRONG_ORIGIN");
    // The worker must open an ordinary fresh search form before this command.
    // Refuse unrecognized filters instead of guessing a potentially narrower query.
    const field = suffix => document.querySelector(`input[id$="-${suffix}"]`);
    const name = field('entityName'), number = field('entityNumber'), id = field('nvBusinessId');
    if (!name || !number || !id || !(nvStartsWithSelected()||nvSearchModeSelected('EXACT_MATCH')||nvInteractiveModeForm()))
      throw new Error("REGISTRY_NV_FORM_CHANGED");
    const businessId = replay?.target?.identifier || '';
    const searchName = businessId ? '' : query.name;
    let searchMode=replay?.mode ?? 'STARTS_WITH', broadTotal=null;
    await wfcAwait("content:nvSearch:556:4",()=>(nvSelectSearchMode(searchMode,deadline)));
    // Form.io redraws Search when filter inputs change. Resolve the current
    // button after that render settles, rather than clicking the old node in
    // the same turn as input/change. Unrelated mask/chat animations must not
    // keep resetting the settle clock for the same button with bound inputs.
    // This stays inside the command deadline and resets on a replaced button.
    const boundButton = () => {
      if (field('entityName')?.value !== searchName || field('entityNumber')?.value !== ''
          || field('nvBusinessId')?.value !== businessId || !nvSearchModeSelected(searchMode)) return false;
      const buttons = [...document.querySelectorAll('button')].filter(el => text(el) === 'Search' && visible(el) && !el.disabled);
      return buttons.length === 1 && buttons[0];
    };
    const bindSearch = (bindDeadline) => wait(() => {
      // Filter changes can replace all three inputs. Rebind only changed
      // values to the current nodes before observing the settled button.
      for (const [suffix,value] of [['entityNumber',''],['nvBusinessId',businessId],['entityName',searchName]]) {
        const input=field(suffix);
        if(!input)return false;
        if(input.value!==value){set(input,value);return false;}
      }
      return boundButton();
    }, Math.max(1,bindDeadline-Date.now()), {settle:200,settlePulse:nvInputSettle,sameCandidate:(prior,current)=>prior===current,action:()=>{
      for (const [suffix,value] of [['entityNumber',''],['nvBusinessId',businessId],['entityName',searchName]]) {
        const input=field(suffix);if(!input)throw new Error('REGISTRY_NV_FORM_CHANGED');
        if(input.value!==value)set(input,value);
      }
    }}).catch(error=>{
      if(error.message==='REGISTRY_RESPONSE_INCOMPLETE')throw new Error('REGISTRY_NV_FORM_NOT_SETTLED');
      throw error;
    });
    if (!businessId) { nvObserved.clear(); nvLastSearch = null; }
    // The initial blank grid and old rows remain visible while ORION searches.
    // A completed loading cycle is mandatory, including for an empty response.
    const submit = async () => {
      const bindDeadline = Math.min(deadline, Date.now() + (replay ? 5000 : 3000));
      let search = await wfcAwait("content:nvSearch:587:19", () => bindSearch(bindDeadline));
      const request=await nvRequestWatch(searchName,searchMode,deadline,businessId);
      if(!request.ready)throw new Error('REGISTRY_NV_HTTP_OBSERVER_UNAVAILABLE');
      let clicks = 0;
      try {
        if (boundButton() !== search) search = await bindSearch(bindDeadline);
        if (!replay && Date.now() >= deadline) throw new Error('REGISTRY_NV_SEARCH_NOT_STARTED');
        if (Date.now() >= deadline || boundButton() !== search || request.started)
          throw new Error('REGISTRY_NV_FORM_NOT_SETTLED');
        // The old organization's rows may still be painted when the new response arrives.
        const oldCells = nvRequireNewGrid ? [...document.querySelectorAll(
          'casex-data-table tbody tr[role="row"], casex-data-table .k-grid-norecords')].filter(visible)
          .map(node=>[node,text(node)]) : [];
        const readGrid = () => {
          if(!request.finished||request.http_status!==200)return false;
          if (businessId && (field('entityName')?.value !== searchName
              || field('entityNumber')?.value !== '' || field('nvBusinessId')?.value !== businessId
              || !nvSearchModeSelected(searchMode))) {
            throw new Error('REGISTRY_NV_FORM_CHANGED');
          }
          if (nvRequireNewGrid && (!boundButton() || oldCells.some(([node,value]) =>
              node.isConnected && visible(node) && text(node)===value))) return false;
          return nvPage('Search Results', nvSearchHeaders,
            !replay&&query.exact_above===20&&searchMode==='STARTS_WITH');
        };
        return await nvChanged(() => {
          if (boundButton() !== search || request.started) throw new Error('REGISTRY_NV_FORM_NOT_SETTLED');
          if (replay) replay.diagnostic.replay_clicks++;
          nvTrace('search-submitted',{name:query.name,search_mode:searchMode});
          clicks++;
          search.click();
        }, readGrid, deadline, {
          requireLoading:!businessId, searchResponse:true, signal:{target:window,type:'message'}, validateSearch:()=>{
            if(request.finished&&request.http_status!==200)throw new Error('REGISTRY_NV_SEARCH_SOURCE_ERROR');
            if(field('entityName')?.value!==searchName)return;
            const rejected=[...document.querySelectorAll('div,span,p')].some(el=>
              !el.childElementCount && visible(el)
              && text(el)==='This field contains unsupported special characters. Please remove them and try again.');
            if(rejected)throw new Error('REGISTRY_NV_SEARCH_CHARACTERS_REJECTED');
          }, retryNotStarted:replay ? null : ()=>{
            if (request.started) return;
            // Re-read the current visible controls. A changed query must not be
            // submitted or allowed to inherit the original query's evidence.
            if (field('entityName')?.value !== searchName || field('entityNumber')?.value !== '' || field('nvBusinessId')?.value !== businessId) return;
            const buttons=[...document.querySelectorAll('button')].filter(el=>text(el)==='Search' && visible(el) && !el.disabled);
            if (business?.getAttribute('aria-selected')==='true'
                && nvSearchModeSelected(searchMode)
                && buttons.length===1) {
              clicks++;
              buttons[0].click();
            }
          }
        });
      } catch (error) {
        error.nvSearchDispatch = {clicks, request_started:request.started, request_finished:request.finished,
          http_status:request.http_status,
          ...(error.nvGridContract ? {grid_contract:error.nvGridContract} : {})};
        throw error;
      } finally {
        if (replay) {
          replay.diagnostic.request_started = request.started;
          replay.diagnostic.http_status = request.http_status;
        }
        request.stop();
      }
    };
    let first=await wfcAwait("content:nvSearch:601:14",()=>(submit()));
    if (businessId) {
      if (first.total !== 1 || first.page !== 1 || first.pages !== 1
          || first.values.length !== 1 || JSON.stringify(first.values[0]) !== replay.target.signature
          || boundButton() === false)
        throw new Error('REGISTRY_NV_RESTORED_RESULTS_CHANGED');
      return first;
    }
    if (!replay && query.exact_above===20 && first.total>query.exact_above) {
      broadTotal=first.total;searchMode='EXACT_MATCH';
      nvTrace('search-narrowed',{name:query.name,broad_total:broadTotal,search_mode:searchMode});
      await wfcAwait("content:nvSearch:605:6",()=>(nvSelectSearchMode(searchMode,deadline)));
      first=await wfcAwait("content:nvSearch:606:12",()=>(submit()));
    }
    first = await wfcAwait("content:nvSearch:608:12",()=>(nvExpandSearchPage(first,deadline)));
    const collected = await wfcAwait("content:nvSearch:609:22",()=>(nvPages('Search Results', nvSearchHeaders, deadline, first)));
    nvTrace('pages-complete',{rows:collected.length});
    const rows = collected.map(({cells,node,page}) => {
      // Keep every completed public row for master identity filtering. An
      // explicit blank business ID uses its visible entity number only as a
      // row key; nvDetail still refuses anything except an observed NV ID.
      const row = nvPublicRow(cells), identifier = row.identifier;
      const prior = nvObserved.get(identifier), signature = JSON.stringify(cells);
      if (prior) {
        // ORION can repeat an identical public record across distinct pages.
        // nvPages has already checked every raw row against the source total,
        // advancing page numbers and non-repeated whole pages. Coalesce only
        // byte-identical cells across pages, never conflicting identities,
        // statuses or same-page repetitions. Preserve the first detail link.
        if (prior.lastPage === page || prior.signature !== signature)
          throw new Error("REGISTRY_NV_RESULTS_INCOMPLETE");
        prior.occurrences += 1;
        prior.lastPage = page;
        return null;
      }
      nvObserved.set(identifier,{...row,node,page,lastPage:page,signature,occurrences:1});
      return row;
    }).filter(Boolean);
    nvRequireNewGrid=false;
    nvLastSearch = {...query};
    nvLastSearchMode = searchMode;
    nvTrace('search-returned',{rows:rows.length});
    return {query,state:'NV',complete:true,verification_pending:false,total:rows.length,rows,
      ...(query.exact_above===20?{search_mode:searchMode,broad_total:broadTotal}:{})};
  }
  function nvFields(identifier) {
    const fields = Object.create(null);
    const entityNumberDetail=/^E\d{7,14}-\d$/.test(identifier);
    const wanted = ['Entity Name','NV Business ID','Entity Status','Entity Type','FEIN','Solicits Charitable Contribution?',
      'IRS Registered Name','Campaign Name','Formation Date in Nevada','Annual Renewal Due Date/Expiration Date',
      ...(entityNumberDetail?['Entity Number']:[])];
    const forms = [...document.querySelectorAll('[role="form"]')].filter(el => [...el.querySelectorAll('h4')].some(h => text(h) === 'Entity Information'));
    if (forms.length !== 1 || !location.hash.includes('screen=Manage-Business&')) return null;
    // Stop at Agent Information. Its duplicate NV Business ID/Status and Las
    // Vegas address must never overwrite nonprofit-corporation identity fields.
    for (const el of forms[0].querySelectorAll('h4, p')) {
      if (el.tagName === 'H4' && text(el) === 'Agent Information') break;
      const label = el.querySelector('strong');
      if (label && wanted.includes(text(label))) {
        if (Object.hasOwn(fields,text(label)) || el.nextElementSibling?.tagName !== 'P') throw new Error("REGISTRY_NV_DETAIL_CHANGED");
        fields[text(label)] = text(el.nextElementSibling);
      }
    }
    if (!wanted.every(k => Object.hasOwn(fields,k))) return null;
    if(entityNumberDetail) {
      if(fields['Entity Number']!==identifier || !['','-'].includes(fields['NV Business ID'])
          || !['Foreign Entities Not Required to Register In Nevada','Charitable Solicitation Registration Statement'].includes(fields['Entity Type']))return null;
    } else if(fields['NV Business ID']!==identifier)return null;
    return fields;
  }
  function nvReservationFields(identifier) {
    if (!location.hash.includes('screen=NameReservationDetails&')) return null;
    const forms=[...document.querySelectorAll('[role="form"]')].filter(el=>[...el.querySelectorAll('h4')].some(h=>text(h)==='Name Reservation Information'));
    if(forms.length!==1)return null;
    const wanted=['Reserved Name','Entity Number','Status','Formation Date','Expiration Date'];
    const fields=Object.create(null);
    let linkedSection=false;
    for(const el of forms[0].querySelectorAll('h4, p')) {
      if(el.tagName==='H4'&&text(el)==='Linked Entity Information') {
        linkedSection=true;
        continue;
      }
      if(linkedSection) {
        if(el.tagName==='H4')break;
        if(el.tagName==='P'&&text(el)){fields['Linked Entity Information']=text(el);break;}
        continue;
      }
      const label=el.querySelector('strong');
      if(label&&wanted.includes(text(label))) {
        if(Object.hasOwn(fields,text(label))||el.nextElementSibling?.tagName!=='P')throw new Error('REGISTRY_NV_DETAIL_CHANGED');
        fields[text(label)]=text(el.nextElementSibling);
      }
    }
    if(!wanted.every(k=>Object.hasOwn(fields,k))||fields['Entity Number']!==identifier||!fields['Reserved Name']||!fields.Status||!fields['Linked Entity Information'])return null;
    return fields;
  }
  async function nvResumeDetail(query, deadline) {
    // Continue only the already-clicked, observed corporate detail. No new
    // search, navigation, identity choice or filing-history substitution.
    if(query?.state!=='NV'||query.operation!=='detail'||!/^NV\d+$/.test(query.identifier)
        ||Object.keys(query).sort().join(',')!=='identifier,operation,state')throw new Error('REGISTRY_COMMAND_INVALID');
    const target=nvObserved.get(query.identifier);
    if(!target || !nvLastSearch)throw new Error('REGISTRY_NV_DETAIL_NOT_OBSERVED');
    const fields=await wait(()=>nvFields(query.identifier),Math.max(1,deadline-Date.now()));
    if(fields['NV Business ID']!==query.identifier || fields['Entity Name']!==target.name)
      throw new Error('REGISTRY_NV_DETAIL_CHANGED');
    return {query,complete:true,source_url:location.href,fields};
  }
  async function nvDetail(query, deadline, {skipHistory=false, returnDiagnostic={replay_clicks:0}}={}) {
    if (query?.state !== 'NV' || query.operation !== 'detail' || !/^(?:NV\d+|(?:NR|C)\d{8}-\d+|E\d{7,14}-\d)$/.test(query.identifier)
        || Object.keys(query).sort().join(',') !== 'identifier,operation,state') throw new Error("REGISTRY_COMMAND_INVALID");
    const target = nvObserved.get(query.identifier), sourceQuery = nvLastSearch;
    if (!target || !sourceQuery) throw new Error("REGISTRY_NV_DETAIL_NOT_OBSERVED");
    const entityNumberDetail=/^E\d{7,14}-\d$/.test(query.identifier);
    if(entityNumberDetail && (target.business_identifier_missing!==true || target.entity_number!==query.identifier
        || !['','Foreign Entities Not Required to Register In Nevada','Charitable Solicitation Registration Statement'].includes(target.entity_type)))throw new Error('REGISTRY_NV_DETAIL_NOT_OBSERVED');
    const sameIdentifier=cells=>cells[1]===query.identifier || entityNumberDetail
      && ['','-'].includes(cells[1]) && cells[2]===query.identifier;
    const onSearch=location.hash.includes('screen=external-GenericFilingsSearch&tabRoute=business');
    nvTrace('detail-started',{identifier:query.identifier,on_search:onSearch,page:target.page});
    // Pagination detaches earlier-page rows too. That does not mean we left
    // the search screen. Return from a detail only when actually on a detail
    // route; otherwise navigate to the saved page and revalidate its row.
    let businessIdPage = null;
    if (!target.node.isConnected && !onSearch) {
      const backLabel=location.hash.includes('screen=NameReservationDetails&')?'Back':'Return To Results';
      const back = [...document.querySelectorAll('button')].find(el => text(el) === backLabel && visible(el));
      if (!back) throw new Error("REGISTRY_NV_DETAIL_NOT_OBSERVED");
      // Returning from a detail mounts inputs before the search-type choices.
      // Wait for the same complete form used on initial navigation, within the
      // original command budget, before searching for the next observed record.
      await wfcAwait("content:nvDetail:711:6",()=>(wait(() => registryDocumentReady(), Math.max(1,deadline-Date.now()), {action:()=>back.click()})));
      // Reuse a restored result set only after checking every original row.
      // A completely reset public return is handled by one same-query replay;
      // a changed query or changed record set must never inherit old evidence.
      const field = suffix => document.querySelector(`input[id$="-${suffix}"]`);
      const restoredQueryMatches = () => field('entityName')?.value === sourceQuery.name
        && field('entityNumber')?.value === '' && field('nvBusinessId')?.value === ''
        && nvSearchModeSelected(nvLastSearchMode);
      const sourceTotal = [...nvObserved.values()].reduce((total,row)=>total+row.occurrences,0);
      const restoreDeadline = Math.min(deadline, Date.now()+5000);
      returnDiagnostic.result = 'waiting';
      const readReturnedGrid = () => {
        let page;
        if (registryDocumentReady()) {
          try { page=nvPage('Search Results',nvSearchHeaders); } catch {}
        }
        if (page && restoredQueryMatches() && page.total === sourceTotal) return {page};
        const blank = page?.total === 0 && nvStartsWithSelected()
          && ['entityName','entityNumber','nvBusinessId'].every(suffix => field(suffix)?.value === '');
        return blank && {blank:true};
      };
      const remaining = () => Math.max(1,restoreDeadline-Date.now());
      let restoredGrid;
      try {
        restoredGrid = await wait(readReturnedGrid,remaining());
        if (restoredGrid.blank) {
          // A temporary blank screen can precede restoration of the original
          // query and grid. Wait for a stable reset before submitting again.
          const settled = await wait(readReturnedGrid,remaining(), {
            settle:1500,
            sameCandidate:(prior,current) => prior.blank === current.blank
          });
          restoredGrid = readReturnedGrid();
          if (!restoredGrid || restoredGrid.blank !== settled.blank)
            throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        }
      } catch (error) {
        if (error.message === 'REGISTRY_RESPONSE_INCOMPLETE' && !restoredQueryMatches())
          throw new Error('REGISTRY_NV_RESTORED_QUERY_CHANGED');
        throw error;
      }
      if (restoredGrid.blank) {
        if (Date.now() >= deadline) throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        returnDiagnostic.result = 'reset';
        if (/^NV\d+$/.test(query.identifier)) {
          returnDiagnostic.result = 'lookup_by_id';
          businessIdPage = await nvSearch(sourceQuery,deadline,{
            mode:'STARTS_WITH',target,diagnostic:returnDiagnostic
          });
          returnDiagnostic.result = 'reopened_by_id';
        } else {
          const priorMode=nvLastSearchMode;
          const priorRows=new Map([...nvObserved].map(([id,row])=>[id,
            {signature:row.signature,occurrences:row.occurrences}]));
          const replayed=await wfcAwait('content:nvDetail:restored-search-replay',
            () => nvSearch(sourceQuery,deadline,{mode:priorMode,diagnostic:returnDiagnostic}));
          if (replayed?.complete !== true || replayed.verification_pending !== false
              || replayed.total !== priorRows.size || nvLastSearchMode !== priorMode
              || nvObserved.size !== priorRows.size || [...priorRows].some(([id,row])=>
                nvObserved.get(id)?.signature !== row.signature
                || nvObserved.get(id)?.occurrences !== row.occurrences))
            throw new Error('REGISTRY_NV_RESTORED_RESULTS_CHANGED');
          returnDiagnostic.result = 'replayed';
        }
      } else {
        returnDiagnostic.result = 'restored';
        let restored = restoredGrid.page;
        if (!restoredQueryMatches()) throw new Error('REGISTRY_NV_RESTORED_QUERY_CHANGED');
        while (restored.page > 1) {
          const expectedPage=restored.page-1,expectedTotal=restored.total;
          const previous = restored.table.querySelector('button[aria-label="Go to the previous page"]');
          if (!previous || previous.disabled) throw new Error('REGISTRY_NV_PAGINATION_INCOMPLETE');
          restored = await wfcAwait("content:nvDetail:730:19",()=>(nvChanged(()=>previous.click(),()=>{
            const fresh=nvPage('Search Results',nvSearchHeaders);
            return fresh.page===expectedPage && fresh.total===expectedTotal && fresh;
          },deadline,{previous:JSON.stringify(restored.values),settle:0})));
        }
        const rows = await wfcAwait("content:nvDetail:735:19",()=>(nvPages('Search Results',nvSearchHeaders,deadline,restored))), restoredIds = new Map();
        if (rows.length !== sourceTotal) throw new Error('REGISTRY_NV_RESTORED_RESULTS_CHANGED');
        for (const {cells,page} of rows) {
          let row;
          try { row=nvPublicRow(cells); }
          catch { throw new Error('REGISTRY_NV_RESTORED_RESULTS_CHANGED'); }
          const prior = nvObserved.get(row.identifier);
          const occurrence = restoredIds.get(row.identifier);
          if (!prior || prior.signature !== JSON.stringify(cells) || occurrence?.page === page)
            throw new Error('REGISTRY_NV_RESTORED_RESULTS_CHANGED');
          restoredIds.set(row.identifier,{page,count:(occurrence?.count||0)+1});
        }
        if (restoredIds.size !== nvObserved.size || [...restoredIds].some(([id,value])=>value.count!==nvObserved.get(id).occurrences))
          throw new Error('REGISTRY_NV_RESTORED_RESULTS_CHANGED');
        const updated = new Set();
        for (const {cells,node,page} of rows) {
          const identifier=nvPublicRow(cells).identifier;
          if(updated.has(identifier))continue;
          updated.add(identifier);
          nvObserved.set(identifier,{...nvObserved.get(identifier),node,page});
        }
      }
      if (!businessIdPage && !restoredQueryMatches()) throw new Error('REGISTRY_NV_RESTORED_QUERY_CHANGED');
    }
    let current = nvObserved.get(query.identifier);
    if (!current || current.name !== target.name || current.entity_type !== target.entity_type) throw new Error("REGISTRY_NV_DETAIL_CHANGED");
    let page = businessIdPage || nvPage('Search Results',nvSearchHeaders);
    while (!businessIdPage && page.page > current.page) {
      const expectedPage=page.page-1,expectedTotal=page.total;
      const previous = page.table.querySelector('button[aria-label="Go to the previous page"]');
      if (!previous || previous.disabled) throw new Error("REGISTRY_NV_PAGINATION_INCOMPLETE");
      page = await wfcAwait("content:nvDetail:764:13",()=>(nvChanged(()=>previous.click(),()=>{
        const fresh=nvPage('Search Results',nvSearchHeaders);
        return fresh.page===expectedPage && fresh.total===expectedTotal && fresh;
      },deadline,{previous:JSON.stringify(page.values),settle:0})));
    }
    const matches = page.values.map((cells,i)=>({cells,node:page.rows[i]})).filter(row=>sameIdentifier(row.cells));
    if (matches.length !== 1 || JSON.stringify(matches[0].cells)!==target.signature)
      throw new Error("REGISTRY_NV_DETAIL_NOT_OBSERVED");
    const link = matches[0].node.querySelector('[role="gridcell"] a');
    if (!link || text(link) !== target.name) throw new Error("REGISTRY_NV_DETAIL_NOT_OBSERVED");
    const reservation=/^(?:NR|C)\d{8}-\d+$/.test(query.identifier)&&['', 'Name Reservation'].includes(target.entity_type);
    // Keep DOM identities, not values: two organizations can have identical
    // filing dates. A prior detail's table must not qualify the new record.
    const priorFilingTables=new Set([...document.querySelectorAll('casex-data-table')].filter(el=>
      [...el.querySelectorAll('h4')].some(h=>text(h)==='Filing History Details')));
    const priorFilingRows=new Set([...priorFilingTables].flatMap(el=>
      [...(el.querySelector('[role="grid"]')?.querySelectorAll('tbody > tr[role="row"]')||[])]));
    nvTrace('detail-row-confirmed',{identifier:query.identifier,page:page.page});
    let detailRetry, detailStarted=false;
    const loading=()=>[...document.querySelectorAll('.app-loader-pane .circle-loader')].some(visible);
    const detailRoute=()=>!location.hash.includes('screen=external-GenericFilingsSearch&tabRoute=business');
    const readDetail=()=>{
      detailStarted ||= loading() || detailRoute();
      return reservation?nvReservationFields(query.identifier):nvFields(query.identifier);
    };
    let fields;
    try {
      fields=await wfcAwait("content:nvDetail:791:13",()=>(wait(readDetail,Math.max(1,deadline-Date.now()),{action:()=>{
        link.click();nvTrace('detail-clicked',{identifier:query.identifier});
        // A result row can render before ORION binds its navigation handler.
        // Retry once only while the original, fully confirmed search remains
        // unchanged and no detail navigation/loading has started.
        detailRetry=setTimeout(()=>{
          if(Date.now()>=deadline || detailStarted || loading() || detailRoute())return;
          try {
            const field=s=>document.querySelector(`input[id$="-${s}"]`);
            if(field('entityName')?.value!==(businessIdPage?'':sourceQuery.name) || field('entityNumber')?.value!==''
                || field('nvBusinessId')?.value!==(businessIdPage?query.identifier:'')
                || !nvSearchModeSelected(businessIdPage?'STARTS_WITH':nvLastSearchMode))return;
            const fresh=nvPage('Search Results',nvSearchHeaders);
            const exact=fresh.values.map((cells,i)=>({cells,node:fresh.rows[i]}))
              .filter(row=>sameIdentifier(row.cells) && JSON.stringify(row.cells)===target.signature);
            if(fresh.page!==(businessIdPage?1:target.page) || exact.length!==1)return;
            const retry=exact[0].node.querySelector('[role="gridcell"] a');
            if(!retry || text(retry)!==target.name)return;
            retry.click();nvTrace('detail-click-retried',{identifier:query.identifier});
          } catch { /* Changed/incomplete search cannot authorize another click. */ }
        },Math.min(3000,Math.max(1,deadline-Date.now())));
      }})));
    } catch(error) {
      if(error.message!=='REGISTRY_RESPONSE_INCOMPLETE')throw error;
      throw new Error(loading()?'REGISTRY_NV_DETAIL_RESPONSE_PENDING'
        : detailRoute()?'REGISTRY_NV_DETAIL_FIELDS_INCOMPLETE':'REGISTRY_NV_DETAIL_NAVIGATION_NOT_STARTED');
    } finally { clearTimeout(detailRetry); }
    nvTrace('detail-returned',{identifier:query.identifier});
    if(reservation) {
      if(fields['Reserved Name']!==target.name)throw new Error('REGISTRY_NV_DETAIL_CHANGED');
      return {query,complete:true,source_url:location.href,fields};
    }
    const evidence = {query,complete:true,source_url:location.href,fields};
    // Populated trial categories keep the existing short path. A blank type
    // requires the existing bound filing-history reader to establish charity
    // scope; it receives no new query, retry, or time allowance.
    const missingEntityType=['','-'].includes(String(fields['Entity Type']||'').trim());
    if (skipHistory && !entityNumberDetail && !missingEntityType && fields['Entity Type']!=='NT7 Business License Other') return evidence;
    try {
      // ORION mounts the entity fields before its filing-history request has
      // rendered. Reading the table immediately can discard the solicitation
      // statement even though it appears a moment later. Observe the first
      // complete page within the existing detail deadline before paging it.
      nvTrace('filings-started');
      let firstFailure = 'REGISTRY_NV_FILINGS_NOT_LOADED';
      let first, filingHeaders=nvFilingHeaders;
      try { first = await wfcAwait("content:nvDetail:833:20",()=>(wait(() => {
        if (!nvFields(query.identifier)) { firstFailure='REGISTRY_NV_DETAIL_NOT_READY'; return false; }
        try {
          filingHeaders=nvFilingSchema();
          const page=nvPage('Filing History Details',filingHeaders);
          if (priorFilingTables.has(page.table) || page.rows.some(row=>priorFilingRows.has(row))) {
            firstFailure='REGISTRY_NV_FILINGS_NOT_REFRESHED'; return false;
          }
          // ORION initially renders the normal empty marker while its history
          // request is still loading. That is not evidence of no filings.
          // A complete nonempty table can outlive an unrelated global spinner;
          // zero rows must wait for loading to finish within this same budget.
          if (page.total===0 && loading()) {
            firstFailure='REGISTRY_NV_FILINGS_RESPONSE_PENDING'; return false;
          }
          // ORION's global spinner also covers unrelated detail requests.
          // A new, complete history table bound to the confirmed business ID
          // is usable while that spinner remains. Partial/old grids still wait.
          return page;
        }
        catch (error) { firstFailure=error.message; return false; }
      },Math.max(1,Math.min(35000,deadline-Date.now()))))); }
      catch (error) {
        throw new Error(error.message==='REGISTRY_RESPONSE_INCOMPLETE'?firstFailure:error.message);
      }
      // ORION's ten-row history pager can repeat the boundary row and omit
      // another filing with the same date. Use its public 50/100-row choice,
      // as for search results, before paging. Preserve total/identity/unique-
      // filing checks; never accept duplicates or extend the detail deadline.
      nvTrace('filings-first-page',{total:first.total,page:first.page});
      first = await wfcAwait("content:nvDetail:862:14",()=>(nvExpandSearchPage(first,deadline,'Filing History Details',filingHeaders)));
      nvTrace('filings-page-size-ready',{total:first.total,page:first.page});
      const filings = await wfcAwait("content:nvDetail:864:22",()=>(nvPages('Filing History Details',filingHeaders,deadline,first)));
      nvTrace('filings-complete',{rows:filings.length});
      evidence.filings = {identifier:query.identifier,name:fields['Entity Name'],complete:true,total:filings.length,
        headers:filingHeaders,rows:filings.map(row=>row.cells)};
    } catch (error) {
      // Optional history failure cannot erase a fully loaded corporate status.
      nvTrace('filings-incomplete');
      evidence.filings = {complete:false,failure_code:/^REGISTRY_[A-Z_]+$/.test(error.message)?error.message:'REGISTRY_NV_FILINGS_INCOMPLETE'};
    }
    return evidence;
  }
  const tnObserved = new Map();
  let tnAbsentDetailProof=null;
  let tnLastDiagnostics=[];
  async function tnRequestWatch(identifier,deadline,onPhase,quietDetail=false) {
    const state={ready:false,started:false,finished:false,http_status:null,retry_after_ms:null,openingHookReady:false,stop:()=>{}};
    if(typeof window.postMessage!=='function')return state;
    const id=crypto.randomUUID(),channel='cc-final-four-tn-phase-v1';
    let timer,resolveReady;
    const ready=new Promise(resolve=>{resolveReady=resolve;});
    const receive=event=>{
      const m=event.data;
      if(event.source!==window||event.origin!==location.origin||m?.channel!==channel||m.direction!=='response'||m.id!==id)return;
      if(m.phase==='ready'){state.ready=true;state.openingHookReady=m.opening_hook_ready===true;clearTimeout(timer);resolveReady();}
      else if(m.phase==='unavailable'){clearTimeout(timer);resolveReady();}
      else if(state.ready&&m.phase==='opening-configured')onPhase('opening-configured');
      else if(state.ready&&m.phase==='started'){state.started=true;onPhase('request-started');}
      else if(state.ready&&state.started&&m.phase==='headers'&&Number.isInteger(m.http_status)){
        state.headers=m.http_status;onPhase('response-headers',{http_status:m.http_status});
      }
      else if(state.ready&&state.started&&['load','error','abort','timeout'].includes(m.phase)){
        state.terminal=m.phase;onPhase('response-'+m.phase);
      }
      else if(state.ready&&state.started&&m.phase==='finished' &&Number.isInteger(m.http_status)&&m.http_status>=0&&m.http_status<=599){
        state.finished=true;state.http_status=m.http_status;
        if(Number.isSafeInteger(m.retry_after_ms)&&m.retry_after_ms>=0)state.retry_after_ms=m.retry_after_ms;
        onPhase('request-finished',{http_status:m.http_status,...(state.retry_after_ms!==null?{retry_after_ms:state.retry_after_ms}:{})});
      }
    };
    window.addEventListener('message',receive);
    state.stop=()=>{clearTimeout(timer);window.removeEventListener('message',receive);
      try{window.postMessage({channel,direction:'request',id,operation:'stop'},location.origin);}catch{}};
    timer=setTimeout(resolveReady,Math.max(1,Math.min(1000,deadline-Date.now())));
    try{window.postMessage({channel,direction:'request',id,operation:'watch',identifier,budget_ms:Math.max(1,deadline-Date.now()),...(quietDetail?{quiet_detail:true}:{})},location.origin);}
    catch{state.stop();return state;}
    await wfcAwait("content:tnRequestWatch:901:4",()=>(ready));
    if(!state.ready)state.stop();
    return state;
  }
  function tnTrace(phase, started, extra={}) {
    // Public lifecycle facts only: no names, contact fields, HTML or tokens.
    if(tnLastDiagnostics.length>=16)return;
    const dialog=document.querySelector('#KendoWindowLevel1');
    tnLastDiagnostics.push({phase,elapsed_ms:Math.max(0,Date.now()-started),
      visibility:['visible','hidden'].includes(document.visibilityState)?document.visibilityState:'unknown',
      dialog_visible:visible(dialog),loading_visible:[...document.querySelectorAll('.k-loading-mask')].some(visible),...extra});
  }
  function tnPage() {
    const grids = [...document.querySelectorAll('.k-grid')].filter(el => el.closest('[id^="SearchResults_"]'));
    if (grids.length !== 1) throw new Error('REGISTRY_TN_GRID_INCOMPLETE');
    const grid = grids[0], table = grid.querySelector('table[role="grid"]');
    if (!table) throw new Error('REGISTRY_TN_GRID_INCOMPLETE');
    const columns = [...table.querySelectorAll('thead th')].map(el=>el.getAttribute('data-field'));
    const required = ['FileNumber','DisplayName','OtherNames','Status','City','StateName','RegistrationDate'];
    if (!required.every(name=>columns.filter(x=>x===name).length===1)) throw new Error('REGISTRY_TN_COLUMNS_CHANGED');
    const rows = [...table.querySelectorAll('tbody > tr')];
    const values = rows.map(tr=>{
      if (tr.children.length !== columns.length) throw new Error('REGISTRY_TN_ROW_CHANGED');
      const get = field => tr.children[columns.indexOf(field)];
      const row = {name:text(get('DisplayName')),identifier:text(get('FileNumber')),city:text(get('City')),region:text(get('StateName')),
        aliases:(get('OtherNames').innerText||'').split(/\r?\n/).map(v=>v.trim()).filter(Boolean),raw_status:text(get('Status')),
        registration_date:text(get('RegistrationDate'))};
      if (!row.name || !/^(?:Un)?CO\d+$/.test(row.identifier) || !row.raw_status) throw new Error('REGISTRY_TN_ROW_CHANGED');
      return row;
    });
    const info = text(grid.querySelector('.k-pager-info'));
    const current = text(grid.querySelector('[aria-current="page"]'));
    if (!rows.length) {
      if (info !== 'No items to display' || current !== '0' || !text(grid).includes('No Records Available')) throw new Error('REGISTRY_TN_EMPTY_INCOMPLETE');
      return {grid,rows,values,total:0,page:1};
    }
    const count = info.match(/^(\d+)\s*-\s*(\d+) of (\d+) items$/);
    if (!count || !/^[1-9]\d*$/.test(current) || Number(count[2])-Number(count[1])+1!==rows.length)
      throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
    return {grid,rows,values,total:Number(count[3]),page:Number(current),first:Number(count[1]),last:Number(count[2])};
  }
  async function tnChanged(action, deadline, previous=null, submittedName=null, submittedNumber='') {
    // Completion requires the observed loading cycle to finish and tnPage
    // to validate every column, row and pager count. An additional page timer
    // can be suspended while hidden and discard that completed grid later.
    const started=Date.now();
    let loadingSeen=false,lastParseError='';
    const loading=()=>[...document.querySelectorAll('[id^="SearchResults_"] .k-loading-mask')].some(visible);
    const completePage=()=>{
      loadingSeen ||= loading();
      if (!loadingSeen || loading()) return false;
      try { const page=tnPage();lastParseError='';return previous!==null&&JSON.stringify(page.values)===previous?false:page; }
      catch (error) { lastParseError=error.message;return false; }
    };
    const gridChanged=mutations=>{
      loadingSeen ||= loading() || mutations.some(m=>[...m.addedNodes].some(n=>n.nodeType===1
        && (n.matches?.('.k-loading-mask') || n.querySelector?.('.k-loading-mask'))));
      return mutations.some(m=>{
        const el=m.target.nodeType===1?m.target:m.target.parentElement;
        return el?.closest?.('[id^="SearchResults_"]') || [...m.addedNodes,...m.removedNodes].some(n=>n.nodeType===1
          && (n.matches?.('[id^="SearchResults_"]') || n.querySelector?.('[id^="SearchResults_"]')));
      });
    };
    try { return await wfcAwait("content:tnChanged:945:17",()=>wait(completePage,
      Math.max(1,Math.min(35000,deadline-Date.now())),{action,relevant:gridChanged})); } catch (error) {
      if(error.message!=='REGISTRY_RESPONSE_INCOMPLETE')throw error;
      if(submittedName!==null && loadingSeen && loading() && Date.now()<deadline){
        const sameForm=()=>tnSearchFieldsMatch(submittedName,submittedNumber);
        if(sameForm()){
          try {
            return await wait(()=>sameForm()?completePage():null,deadline-Date.now(),{relevant:gridChanged});
          } catch (pendingError) {
            if(pendingError.message!=='REGISTRY_RESPONSE_INCOMPLETE')throw pendingError;
          }
        }
      }
      if(lastParseError==='REGISTRY_TN_EMPTY_INCOMPLETE'){
        const grid=document.querySelector('[id^="SearchResults_"] .k-grid');
        tnTrace('empty-grid-incomplete',started,{zero_page:text(grid?.querySelector('[aria-current="page"]'))==='0',
          empty_pager:text(grid?.querySelector('.k-pager-info'))==='No items to display',
          empty_marker:text(grid).includes('No Records Available'),loading_seen:loadingSeen});
      }
      throw new Error(lastParseError || (!loadingSeen ? 'REGISTRY_TN_SEARCH_NOT_STARTED' : loading() ? 'REGISTRY_TN_RESPONSE_PENDING' : 'REGISTRY_TN_RESPONSE_INCOMPLETE'));
    }
  }
  async function tnCloseDetail(deadline) {
    const dialog=document.querySelector('#KendoWindowLevel1');
    if (visible(dialog)) {
      const close=dialog.parentElement.querySelector('button[aria-label="Close"]');
      if (!close) throw new Error('REGISTRY_TN_DETAIL_CHANGED');
      // Kendo closes asynchronously. Do not submit the next alias while its
      // modal is still intercepting the search controls.
      try {
        await wfcAwait("content:tnCloseDetail:971:8",()=>(wait(()=>!visible(dialog),Math.max(1,deadline-Date.now()),{action:()=>close.click()})));
      } catch(error) {
        if(error.message!=='REGISTRY_RESPONSE_INCOMPLETE')throw error;
        throw new Error('REGISTRY_TN_DETAIL_CLOSE_PENDING');
      }
    }
  }
  let tnPendingGrid=null;
  function tnSearchFieldsMatch(name,number='') {
    return document.querySelector('input[id^="Name_"]')?.value===name
      && document.querySelector('input[id^="Filenumber_"]')?.value===number
      && document.querySelector('input[id^="City_"]')?.value==='';
  }

  function tnGridLoadingFor(command) {
    return !!tnPendingGrid && tnPendingGrid.command===command &&
      tnSearchFieldsMatch(tnPendingGrid.name,tnPendingGrid.number) &&
      [...document.querySelectorAll('[id^="SearchResults_"] .k-loading-mask')].some(visible);
  }
  async function tnSearch(query,deadline,pendingGrid=null) {
    const keys=Object.keys(query||{}).sort().join(',');
    const byNumber=keys==='identifier,operation,state' && typeof query.identifier==='string' && /^CO[0-9]+$/.test(query.identifier);
    const byName=keys==='name,operation,state' && typeof query.name==='string' && query.name.trim() && query.name.length<=500;
    if(query?.state!=='TN'||query.operation!=='search'||!(byNumber||byName)) throw new Error('REGISTRY_COMMAND_INVALID');
    const name=byNumber?'':query.name, number=byNumber?query.identifier:'';
    await wfcAwait("content:tnSearch:981:4",()=>(tnCloseDetail(deadline)));
    const button=()=>[...document.querySelectorAll('button[id^="Search_"]')].find(el=>visible(el)&&!el.disabled&&text(el)==='Search');
    let search;
    try { search=await wfcAwait("content:tnSearch:984:17",()=>(wait(button,Math.max(1,Math.min(12000,deadline-Date.now()))))); }
    catch { throw new Error('NY_CONNECTOR_TN_VERIFICATION_OR_FORM_PENDING'); }
    // Normal page readiness only: never click verification or read its token.
    if(Date.now()>=deadline)throw new Error('NY_CONNECTOR_TN_VERIFICATION_OR_FORM_PENDING');
    set(document.querySelector('input[id^="Name_"]'),name);
    set(document.querySelector('input[id^="Filenumber_"]'),number);
    set(document.querySelector('input[id^="City_"]'),'');
    tnObserved.clear();
    tnAbsentDetailProof=null;
    let page;
    try {
      page=await wfcAwait("content:tnSearch:991:13",()=>tnChanged(()=>{
        search.click();
        if(pendingGrid)tnPendingGrid=pendingGrid;
      },pendingGrid?.deadline??deadline,null,name,number));
    } finally {
      if(tnPendingGrid===pendingGrid)tnPendingGrid=null;
    }
    if(byNumber && (!tnSearchFieldsMatch(name,number) || page.total!==1 || page.values.length!==1
        || page.values[0].identifier!==number))throw new Error('REGISTRY_TN_DETAIL_CHANGED');
    const total=page.total;
    // Only an already submitted, complete single page can finish late.
    // Never start pagination or another search with this additional time.
    if(pendingGrid && page.page===1 && page.values.length===total)
      deadline=pendingGrid.deadline;
    if (total > 1000) throw new Error('REGISTRY_TN_RESULT_LIMIT');
    if (Date.now()>=deadline) throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
    const nextPage=async(action,previous)=>{
      if(Date.now()>=deadline)throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
      try {return await tnChanged(action,deadline,previous);}
      catch {throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');}
    };
    if (total > 500) {
      // The state resets to ten rows after every search. Use the registry's
      // own page-size selector to cover a large result without 50+ requests.
      const selector=page.grid.querySelector('[role="combobox"][aria-label="Page sizes drop down"]');
      if (!visible(selector)) throw new Error('REGISTRY_TN_RESULT_LIMIT');
      selector.click();
      const option=await wait(()=>[...document.querySelectorAll('[role="option"]')]
        .find(el=>visible(el)&&text(el)==='100'),Math.max(1,Math.min(3000,deadline-Date.now())));
      page=await nextPage(()=>option.click(),JSON.stringify(page.values));
      if(page.total!==total||page.page!==1||page.values.length!==100)
        throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
    }
    const rows=[];
    const pageLimit=total>500?10:50;
    for(let expected=1;expected<=pageLimit;expected++) {
      if(Date.now()>=deadline||page.total!==total||page.page!==expected
          ||(total>0&&(page.first!==rows.length+1||page.last>total)))
        throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
      for(let i=0;i<page.values.length;i++) {
        const row=page.values[i];
        if(tnObserved.has(row.identifier))throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
        tnObserved.set(row.identifier,{...row,page:expected,search_name:name,search_number:number,signature:JSON.stringify(row)});rows.push(row);
      }
      if(rows.length===total)return {query,state:'TN',complete:true,verification_pending:false,total,rows};
      const next=page.grid.querySelector('button[aria-label="Go to the next page"]');
      if(rows.length>total||!next||next.getAttribute('aria-disabled')==='true')throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
      page=await wfcAwait("content:tnSearch:1003:11",()=>nextPage(()=>next.click(),JSON.stringify(page.values)));
    }
    throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
  }
  function tnFields(row) {
    const dialog=document.querySelector('#KendoWindowLevel1');
    if(!visible(dialog))return null;
    const fields={Name:text(dialog.querySelector('h2'))};
    for(const el of dialog.querySelectorAll('h4')) {
      const pair=text(el).match(/^(Status|CO Number|Registration Date|Expiration Date):\s*(.*)$/);
      if(pair) { if(Object.hasOwn(fields,pair[1]))throw new Error('REGISTRY_TN_DETAIL_CHANGED');fields[pair[1]]=pair[2]; }
    }
    if(fields['CO Number']!==row.identifier||!fields.Name||!fields.Status||!Object.hasOwn(fields,'Registration Date'))return null;
    // An absent expiration in a completed detail stays blank for master policy.
    fields['Expiration Date'] ||= '';
    const escaped=s=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    const suffix=new RegExp('\\s'+escaped(row.city)+'\\s+'+escaped(row.region)+'\\s+\\d{5}(?:-\\d{4})?$','i');
    const printed=[...dialog.querySelectorAll('.col-md-6 > h4')].map(text);
    const addresses=printed.filter(s=>suffix.test(s));
    if(addresses.length>1)throw new Error('REGISTRY_TN_ADDRESS_AMBIGUOUS');
    if(!addresses.length){
      // The summary can show a different office from the grid. Preserve the
      // visible, uniquely identifiable address for the master's review.
      addresses.push(...printed.filter(s=>/^(?:\d+\s+\S+|P\.?\s*O\.?\s+BOX\s+\d+)\s+.*\s[A-Z]{2}\s+\d{5}(?:-\d{4})?$/i.test(s)));
    }
    if(addresses.length>1)throw new Error('REGISTRY_TN_ADDRESS_AMBIGUOUS');
    fields.Address=addresses[0]||'';
    const purposes=[...dialog.querySelectorAll('h4')].filter(el=>text(el)==='Purpose');
    if(purposes.length>1)throw new Error('REGISTRY_TN_PURPOSE_AMBIGUOUS');
    const purpose=purposes[0]?.nextElementSibling;
    if(purpose?.tagName==='P' && visible(purpose))fields.Purpose=text(purpose).slice(0,6000);
    return fields;
  }
  function tnFinancials(dialog) {
    const link=[...dialog.querySelectorAll('#DetailsTabStrip > li > a')].find(el=>/^Financials \(\d+\)$/.test(text(el)));
    if(!link)throw new Error('REGISTRY_TN_FINANCIALS_INCOMPLETE');
    const count=Number(text(link).match(/\((\d+)\)/)[1]);
    if(count>500)throw new Error('REGISTRY_TN_FINANCIALS_INCOMPLETE');
    if(link.parentElement.getAttribute('aria-expanded')!=='true')link.click();
    const panel=dialog.querySelector('#DetailsTabStrip-1');
    const table=panel?.querySelector('table[role="grid"]');
    const columns=[...(table?.querySelectorAll('thead th')||[])].map(text);
    const index=columns.indexOf('Fiscal Year End');
    const rows=[...(table?.querySelectorAll('tbody > tr')||[])];
    if(index<0||rows.length!==count||columns.filter(c=>c==='Fiscal Year End').length!==1)throw new Error('REGISTRY_TN_FINANCIALS_INCOMPLETE');
    // Revenue and individual officer/contact information are not collected.
    return {financial_periods:rows.map(row=>{if(row.children.length!==columns.length)throw new Error('REGISTRY_TN_FINANCIALS_INCOMPLETE');return text(row.children[index]);}),financial_count:count};
  }
  function tnConfirmedAbsentFinancials(dialog, selected) {
    // The public detail can have only an Officers tab. Confirm the same loaded
    // detail after the normal financial-table wait before calling it empty.
    if (!visible(dialog) || tnFields(selected)?.['CO Number']!==selected.identifier) return false;
    const tabs=[...dialog.querySelectorAll('#DetailsTabStrip > li > a')].map(text);
    if(tabs.length) return tabs.every(label=>/^Officers \(\d+\)$/.test(label));
    const strip=dialog.querySelector('ul#DetailsTabStrip.k-panelbar[data-role="panelbar"][role="tree"]');
    return !!strip && strip.children.length===0 && !text(strip)
      && !dialog.querySelector('[aria-busy="true"],.k-loading-mask,.k-loading-image');
  }
  async function tnDetail(query,deadline,quietDetail=false,allowRecovery=true) {
    if(query?.state!=='TN'||query.operation!=='detail'||!/^CO\d+$/.test(query.identifier)
        ||Object.keys(query).sort().join(',')!=='identifier,operation,state')throw new Error('REGISTRY_COMMAND_INVALID');
    tnAbsentDetailProof=null;
    const selected=tnObserved.get(query.identifier);
    if(!selected)throw new Error('REGISTRY_TN_DETAIL_NOT_OBSERVED');
    const started=Date.now();
    tnTrace('detail-start',started);
    await wfcAwait("content:tnDetail:1057:4",()=>(tnCloseDetail(deadline)));
    tnTrace('prior-closed',started);
    let page=tnPage();
    while(page.page!==selected.page) {
      const direction=page.page>selected.page?'previous':'next';
      const button=page.grid.querySelector(`button[aria-label="Go to the ${direction} page"]`);
      if(!button||button.getAttribute('aria-disabled')==='true')throw new Error('REGISTRY_TN_PAGINATION_INCOMPLETE');
      page=await wfcAwait("content:tnDetail:1064:11",()=>(tnChanged(()=>button.click(),deadline,JSON.stringify(page.values))));
    }
    const indexes=page.values.map((row,index)=>({row,index})).filter(({row})=>row.identifier===selected.identifier);
    if(indexes.length!==1||indexes[0].row.name!==selected.name)throw new Error('REGISTRY_TN_DETAIL_CHANGED');
    const buttons=[...page.rows[indexes[0].index].querySelectorAll('button')].filter(el=>text(el)==='Details');
    if(buttons.length!==1)throw new Error('REGISTRY_TN_DETAIL_NOT_OBSERVED');
    const detailEnd=Math.min(deadline,Date.now()+25000);
    const transferEnd=Math.min(deadline-12000,detailEnd+(quietDetail?18000:8000));
    const request=await wfcAwait("content:tnDetail:1071:18",()=>(tnRequestWatch(selected.identifier,Math.max(detailEnd,transferEnd),(phase,extra)=>tnTrace(phase,started,extra),quietDetail)));
    if(Date.now()>=detailEnd){request.stop();throw new Error('REGISTRY_RESPONSE_INCOMPLETE');}
    let retryTimer,detailStarted=false,retryUsed=false;
    const loading=()=>[...document.querySelectorAll('.k-loading-mask')].some(visible);
    const readDetail=()=>{
      detailStarted ||= request.started || visible(document.querySelector('#KendoWindowLevel1')) || loading();
      if(request.finished&&request.http_status===429){
        const error=new Error('REGISTRY_TN_RATE_LIMITED');error.retryAfterMs=request.retry_after_ms;throw error;
      }
      if(request.finished&&([502,503,504].includes(request.http_status)
          || request.http_status===0&&['abort','timeout','error'].includes(request.terminal))){
        throw new Error('REGISTRY_TN_DETAIL_TRANSFER_FAILED');
      }
      if(request.ready&&(!request.finished||request.http_status!==200)){
        // Headers and a freshly populated, record-bound dialog independently
        // identify a successful response when loadend delivery is delayed.
        if(request.finished||request.headers!==200||!request.started||loading()
            || ['error','timeout','abort'].includes(request.terminal))return null;
        const fields=tnFields(selected);
        return fields&&fields.Name===selected.name?fields:null;
      }
      return tnFields(selected);
    };
    let fields;
    const publicError=event=>{
      // Report a bounded category, never the site's raw error or stack.
      const message=typeof event.message==='string'?event.message:'';
      const category=/dataItem|getEventGrid|getRowForEdit/.test(message)?'grid-binding'
        :/Details_[a-f0-9]+.*(?:not a function|not defined)/i.test(message)?'details-handler'
        :event.error?.name==='TypeError'?'type-error':'other';
      tnTrace('public-error',started,{category});
    };
    window.addEventListener?.('error',publicError);
    try {
      fields=await wfcAwait("content:tnDetail:1094:13",()=>(wait(readDetail,Math.max(1,detailEnd-Date.now()),{signal:{target:window,type:'message'},action:()=>{
        tnTrace('detail-click',started,{watch_ready:request.ready,opening_hook_ready:request.openingHookReady});
        buttons[0].click();
        // Kendo can hide the prior modal before binding the next Details
        // action. Repeat only an unstarted click against the unchanged,
        // fully observed public row, within this original detail deadline.
        if(allowRecovery&&detailEnd-Date.now()>1500)retryTimer=setTimeout(()=>{
          if(Date.now()>=detailEnd || !request.ready || request.started || detailStarted || loading()
              || visible(document.querySelector('#KendoWindowLevel1')))return;
          try {
            if(!tnSearchFieldsMatch(selected.search_name,selected.search_number||''))return;
            const fresh=tnPage();
            const matches=fresh.values.map((row,index)=>({row,index}))
              .filter(({row})=>row.identifier===selected.identifier);
            if(fresh.page!==selected.page || matches.length!==1
                || JSON.stringify(matches[0].row)!==selected.signature)return;
            const freshButtons=[...fresh.rows[matches[0].index].querySelectorAll('button')]
              .filter(el=>text(el)==='Details');
            if(freshButtons.length!==1)return;
            retryUsed=true;tnTrace('detail-retry',started);freshButtons[0].click();
          } catch { /* Changed or incomplete evidence cannot authorize a retry. */ }
        },750);
      }})));
    } catch(error) {
      tnTrace('detail-incomplete',started,{request_observed:detailStarted,retried:retryUsed});
      // The public record request can precede the dialog itself. Its watcher
      // is bound to the selected CO and the current document. The same-record
      // checks below still require the actual detail to arrive.
      const awaitingHeaders=quietDetail && request.ready && request.headers==null;
      if(error.message==='REGISTRY_RESPONSE_INCOMPLETE' && request.started && !request.finished
          && !request.terminal && transferEnd>Date.now() && tnObserved.get(selected.identifier)===selected
          && ((request.headers===200 && loading()) || awaitingHeaders)) {
        try {
          const sameRecord=()=>tnObserved.get(selected.identifier)===selected
            && tnSearchFieldsMatch(selected.search_name,selected.search_number||'');
          fields=await wait(()=>{
            if(!sameRecord())return null;
            const value=readDetail();
            return value?.Name===selected.name?value:null;
          },transferEnd-Date.now(),{signal:{target:window,type:'message'}});
        } catch (pendingError) { error=pendingError; }
      }
      if(!fields) {
        if(error.message==='REGISTRY_TN_DETAIL_TRANSFER_FAILED'&&allowRecovery&&!retryUsed
            &&detailEnd-Date.now()>=1500&&!loading()&&tnObserved.get(selected.identifier)===selected
            &&tnSearchFieldsMatch(selected.search_name,selected.search_number||'')){
          request.stop();window.removeEventListener?.('error',publicError);clearTimeout(retryTimer);
          tnTrace('transfer-retry',started);
          return tnDetail(query,detailEnd,quietDetail,false);
        }
        if(error.message==='REGISTRY_RESPONSE_INCOMPLETE'&&request.started&&!request.finished)
          throw new Error('REGISTRY_TN_DETAIL_RESPONSE_PENDING');
        if(error.message==='REGISTRY_RESPONSE_INCOMPLETE' && !detailStarted)
          throw new Error(retryUsed?'REGISTRY_TN_DETAIL_RETRY_NOT_STARTED':'REGISTRY_TN_DETAIL_NOT_STARTED');
        throw error;
      }
    } finally {clearTimeout(retryTimer);request.stop();window.removeEventListener?.('error',publicError);}
    tnTrace('detail-ready',started);
    try { Object.assign(fields,await wfcAwait("content:tnDetail:1126:31",()=>(wait(()=>{
      try {return tnFinancials(document.querySelector('#KendoWindowLevel1'));}
      catch(error) {if(error.message==='REGISTRY_TN_FINANCIALS_INCOMPLETE')return null;throw error;}
    },Math.max(1,Math.min(12000,deadline-Date.now())))))); }
    catch {
      const dialog=document.querySelector('#KendoWindowLevel1');
      const empty=tnConfirmedAbsentFinancials(dialog,selected);
      fields.financial_count=empty?0:-1;
      fields.financial_periods=[];
      if(empty)fields.financial_history_absent=true;
    }
    if(fields.financial_history_absent===true || (Number.isInteger(fields.financial_count)
        && fields.financial_count>=0 && fields.financial_periods?.length===fields.financial_count)) {
      const dialog=document.querySelector('#KendoWindowLevel1');
      const fresh=tnFields(selected);
      const financial=fields.financial_history_absent===true?null:
        JSON.stringify({financial_count:fields.financial_count,financial_periods:fields.financial_periods});
      if(fresh && (financial===null?tnConfirmedAbsentFinancials(dialog,selected):tnSnapshotFinancialProof(dialog)===financial))
        tnAbsentDetailProof={dialog,selected,fields:JSON.stringify(fresh),financial};
    }
    return {query,complete:true,fields};
  }
  function ncLabeled(scope, allowed) {
    const fields={};
    for(const label of scope.querySelectorAll('.para-small > .boldSpan')) {
      const key=text(label).replace(/:$/,'').trim();
      if(!allowed.includes(key))continue;
      if(Object.hasOwn(fields,key))throw new Error('REGISTRY_NC_DUPLICATE_FIELD');
      fields[key]=text(label.parentElement).slice(text(label).length).trim();
    }
    return fields;
  }
  let ncSubmissionStarted = null;
  function ncRequestTimings() {
    // Diagnose the public form's own requests without sending a request or
    // exporting URLs, query strings, headers, response bodies or verification data.
    try {
      if (ncSubmissionStarted === null || typeof performance === 'undefined') return [];
      return performance.getEntriesByType('resource').slice(-64).filter(entry =>
        entry.startTime >= ncSubmissionStarted && ['fetch','xmlhttprequest'].includes(entry.initiatorType)
        && new URL(entry.name, location.href).origin === location.origin
      ).slice(-8).map(entry => ({
        after_ms: Math.max(0, Math.round(entry.startTime - ncSubmissionStarted)),
        duration_ms: Math.max(0, Math.round(entry.duration || 0)),
        status: Number.isInteger(entry.responseStatus) && entry.responseStatus >= 100 && entry.responseStatus <= 599 ? entry.responseStatus : 0,
        search_route: new URL(entry.name, location.href).pathname.toLowerCase().startsWith('/online_services/search/')
      }));
    } catch { return []; }
  }
  function ncForm(query) {
    if(query?.state!=='NC'||query.operation!=='search'||typeof query.name!=='string'||!query.name.trim()||query.name.length>500)
      throw new Error('REGISTRY_NC_QUERY_INVALID');
    if(location.pathname!=='/online_services/search/by_title/search_charities')throw new Error('REGISTRY_NC_FORM_CHANGED');
    const input=document.querySelector('#SearchCriteria'),words=document.querySelector('#Words'),button=document.querySelector('#SubmitButton'),print=document.querySelector('#Print');
    if(query.search_mode&&!['ALL_WORDS','EXACT_MATCH'].includes(query.search_mode))throw new Error('REGISTRY_NC_QUERY_INVALID');
    const mode=query.search_mode==='ALL_WORDS'?'All Words':query.search_mode==='EXACT_MATCH'?'Exact':'Starting With';
    const starts=words&&[...words.options].find(o=>text(o)===mode);
    if(!input||!starts||!visible(button)||button.disabled||!print)throw new Error('REGISTRY_NC_FORM_CHANGED');
    // NC wires SearchTypeChanged() to change. Do not dispatch it again when
    // the requested public mode is already selected.
    if(words.value!==starts.value)set(words,starts.value);
    set(input,query.name);if(print.checked)print.click();
    // Dispatch the ordinary form action before acknowledging it. A deferred
    // timer in a background tab can be throttled after the worker has already
    // started waiting for the results document. NC's action starts an async
    // request, so the message reply is sent before the resulting navigation.
    ncSubmissionStarted = typeof performance !== 'undefined' ? performance.now() : null;
    button.click();return {ok:true,phase:'submitted'};
  }
  function ncIdleSearch(query) {
    if(query?.state!=='NC'||query.operation!=='search'||typeof query.name!=='string'||!query.name.trim()||query.name.length>500)
      return false;
    if(location.pathname!=='/online_services/search/by_title/search_charities'||!registryDocumentReady())return false;
    const input=document.querySelector('#SearchCriteria'),words=document.querySelector('#Words'),button=document.querySelector('#SubmitButton'),print=document.querySelector('#Print');
    const mode=query.search_mode==='ALL_WORDS'?'All Words':query.search_mode==='EXACT_MATCH'?'Exact':'Starting With';
    const starts=words&&[...words.options].find(o=>text(o)===mode);
    return !!(input&&input.value===query.name&&starts&&words.value===starts.value&&print&&!print.checked
      &&visible(button)&&!button.disabled&&text(button)==='Search');
  }
  function ncReadiness(query) {
    const button=document.querySelector('#SubmitButton');
    return {document_complete:document.readyState==='complete',visible:document.visibilityState==='visible',
      search_form:location.pathname==='/online_services/search/by_title/search_charities',
      results_page:location.pathname==='/online_services/search/Charities_Results',
      processing:!!button&&(button.disabled||text(button)==='Processing'),
      query_matches:document.querySelector('#SearchCriteria')?.value===query.name,
      idle:ncIdleSearch(query),requests:ncRequestTimings()};
  }
  function ncRetry(query) {
    if(query?.state!=='NC'||query.operation!=='search'||typeof query.name!=='string'||!query.name.trim()||query.name.length>500)
      throw new Error('REGISTRY_NC_QUERY_INVALID');
    if(location.pathname!=='/online_services/search/by_title/search_charities'||!registryDocumentReady())
      return {ok:false,phase:'pending'};
    const input=document.querySelector('#SearchCriteria'),words=document.querySelector('#Words'),button=document.querySelector('#SubmitButton'),print=document.querySelector('#Print');
    const mode=query.search_mode==='ALL_WORDS'?'All Words':query.search_mode==='EXACT_MATCH'?'Exact':'Starting With';
    const starts=words&&[...words.options].find(o=>text(o)===mode);
    if(!input||input.value!==query.name||!starts||words.value!==starts.value||!print||print.checked
        ||!visible(button)||button.disabled||text(button)!=='Search')return {ok:false,phase:'changed'};
    // Ordinary public action only: no reload, challenge action, private
    // request, query rewrite or timer that outlives the worker's deadline.
    button.click();return {ok:true,phase:'submitted'};
  }
  function ncChangedCard(field) {
    return Object.assign(new Error('REGISTRY_NC_CARD_CHANGED'), {ncCardField:field});
  }
  async function ncRows(query,budgetMs=45000) {
    const deadline=Date.now()+Math.max(1,Math.min(45000,budgetMs));
    if(location.pathname!=='/online_services/search/Charities_Results')throw new Error('REGISTRY_NC_RESULTS_CHANGED');
    const main=document.querySelector('main'),body=text(main);
    const count=/Records Found:\s*(\d+)\b/.exec(body),searched=/Words:\s*(Starting With|All Words|Exact)\s+Organization Name\s+(.+?)\s+Search Time\s/.exec(body);
    const expectedMode=query.search_mode==='ALL_WORDS'?'All Words':query.search_mode==='EXACT_MATCH'?'Exact':'Starting With';
    if(!count||!searched||searched[1]!==expectedMode||searched[2].toLocaleLowerCase()!==query.name.replace(/\s+/g,' ').trim().toLocaleLowerCase())throw new Error('REGISTRY_NC_QUERY_CHANGED');
    const total=Number(count[1]);
    let buttons=[...main.querySelectorAll('#resultsSection .usa-accordion__button')];
    // A larger paginated result is incomplete until every displayed record can
    // be collected. Never infer zero from an absent or partially loaded card.
    if(total>100||buttons.length>100)throw new Error('REGISTRY_NC_PAGINATION_INCOMPLETE');
    const rows=[],seen=new Set(),visited=new Set();
    const pageNumber=()=>{
      const links=[...document.querySelectorAll('main .usa-pagination__button.usa-current')];
      if(!links.length)return 1;
      if(links.length!==1||!/^\d+$/.test(text(links[0])))throw new Error('REGISTRY_NC_PAGINATION_INCOMPLETE');
      return Number(text(links[0]));
    };
    let page=1;
    for(let pass=0;pass<3;pass++) {
      if(pageNumber()!==page||visited.has(page))throw new Error('REGISTRY_NC_PAGINATION_INCOMPLETE');
      visited.add(page);
      const oldSignature=JSON.stringify(buttons.map(b=>text(b.querySelector('.searchHeader'))));
    for(const button of buttons) {
      if(Date.now()>=deadline)throw new Error('REGISTRY_NC_RESPONSE_TIMEOUT');
      const panel=document.getElementById(button.getAttribute('aria-controls'));
      if(!panel)throw ncChangedCard('panel');
      if(button.getAttribute('aria-expanded')!=='true')button.click();
      await wfcAwait("content:ncRows:1248:6",()=>(wait(()=>visible(panel)&&panel,Math.max(1,Math.min(3000,deadline-Date.now())))));
      const fields=ncLabeled(panel,['CSL Type','Status','License','Expiration Date','Extension End Date']);
      // A license may expose multiple legal names and DBAs. They are identity
      // alternatives, not duplicate scalar status/date fields. Bind the card's
      // displayed name and license to these source-labeled names; the master
      // still decides whether any candidate belongs to the requested entity.
      const legal=[],other=[];
      for(const label of panel.querySelectorAll('.para-small > .boldSpan')) {
        const key=text(label).replace(/:$/,'').trim();
        if(!['CSL Legal Name','CSL DBA Name'].includes(key))continue;
        const value=text(label.parentElement).slice(text(label).length).trim();
        if(!value||value.length>500)throw ncChangedCard('name-value');
        (key==='CSL Legal Name'?legal:other).push(value);
      }
      const headerText=text(button.querySelector('.searchHeader'));
      // Read the source shape, not an application-status allowlist. A plain
      // source-bound name and official profile can identify a numberless card
      // without establishing its regulatory scope or filing status. The master
      // interprets known categories and keeps unknown matching records on hold.
      const header=headerText.match(/^(.+?)\s*•\s*\(((?:SL|EX)\d+)\)$/);
      const numberless=!fields.License&&!header;
      const unsupportedDenied=!fields.License&&['Not Determined','CSL Exempt Organization'].includes(fields['CSL Type'])&&fields.Status==='Denied';
      const unsupportedInactive=!fields.License&&fields['CSL Type']==='In-Process'&&fields.Status==='Expired Inactive';
      if((unsupportedDenied||unsupportedInactive)&&(fields['Expiration Date']||fields['Extension End Date']))
        throw ncChangedCard('numberless-dates');
      const displayName=numberless?headerText:header?.[1].trim();
      const names=[...new Set([...legal,...other])];
      if(!legal.length||names.length>32)throw ncChangedCard('name-count');
      if(!numberless&&(!header||header[2]!==fields.License))throw ncChangedCard('license-header');
      if(!names.includes(displayName))throw ncChangedCard('display-name');
      fields['CSL Legal Name']=legal[0];fields.display_name=displayName;fields.aliases=names.filter(n=>n!==fields.display_name);
      const links=[...panel.querySelectorAll('a[href]')].filter(a=>/^\/online_services\/search\/charities_profile\/\d+$/.test(a.getAttribute('href')));
      if(links.length!==1)throw ncChangedCard('profile-link');
      if(!fields['CSL Legal Name']||!fields['CSL Type']||!fields.Status||(!numberless&&!fields.License))throw ncChangedCard('required-fields');
      const identity=numberless?links[0].getAttribute('href'):fields.License;
      if(seen.has(identity))throw ncChangedCard('duplicate-identifier');
      if(numberless)fields.License='';
      if(!Object.hasOwn(fields,'Expiration Date')) {
        // NC retains an EX/SL number on some explicitly In-Process cards.
        // Their absent expiration is not an incomplete ordinary license.
        const numberedPending=fields['CSL Type']==='In-Process'&&fields.Status==='In-Process'&&/^(SL|EX)\d+$/.test(fields.License||'');
        const undatedActive=fields['CSL Type']==='Charitable Organization'&&fields.Status==='Current Active'&&/^SL\d+$/.test(fields.License||'')&&!fields['Extension End Date'];
        if(!numberless&&!numberedPending&&!undatedActive&&fields['CSL Type']!=='CSL Exempt Organization')throw new Error('REGISTRY_NC_CARD_INCOMPLETE');
        fields['Expiration Date']='';
      }
      fields.profile_url=new URL(links[0].getAttribute('href'),location.origin).href;
      seen.add(identity);rows.push(fields);
    }
      if(rows.length>100)throw new Error('REGISTRY_NC_PAGINATION_INCOMPLETE');
      const next=document.querySelector('main #Page_a_'+(page+1));
      if(!next)break;
      if(pass===2||!visible(next)||next.getAttribute('href')!=='#'||next.getAttribute('aria-disabled')==='true')
        throw new Error('REGISTRY_NC_PAGINATION_INCOMPLETE');
      buttons=await wfcAwait("content:ncRows:1301:14",()=>(wait(()=>{
        const current=document.querySelector('main'),value=text(current);
        const newCount=/Records Found:\s*(\d+)\b/.exec(value),newSearch=/Words:\s*(Starting With|All Words|Exact)\s+Organization Name\s+(.+?)\s+Search Time\s/.exec(value);
        if(!newCount||Number(newCount[1])!==total||!newSearch||newSearch[1]!==expectedMode
          ||newSearch[2].toLocaleLowerCase()!==query.name.replace(/\s+/g,' ').trim().toLocaleLowerCase())throw new Error('REGISTRY_NC_QUERY_CHANGED');
        const fresh=[...current.querySelectorAll('#resultsSection .usa-accordion__button')];
        if(pageNumber()!==page+1||JSON.stringify(fresh.map(b=>text(b.querySelector('.searchHeader'))))===oldSignature)return null;
        if(!fresh.length||fresh.length>100)throw new Error('REGISTRY_NC_PAGINATION_INCOMPLETE');
        return fresh;
      },Math.max(1,deadline-Date.now()),{action:()=>next.click()})));
      page++;
    }
    // NC's displayed count can group repeated pending applications by legal
    // name while rendering their distinct profile IDs as separate cards.
    // Retain every fully read card. Accept only this exact grouped-count
    // reconciliation; missing cards, repeated licenses/profiles and arbitrary
    // count changes still fail. No pending application is silently discarded.
    // This newly retained category has no observed pending-name grouping.
    // Require the full displayed count; never earn coverage from a dropped row.
    const countMismatch=()=>Object.assign(new Error('REGISTRY_NC_RESULT_COUNT_MISMATCH'),{
      ncPartialCandidates:{schema:1,state:'NC',query,complete:false,verification_pending:false,
        displayed_total:total,rows,source_url:location.href}});
    if(rows.some(row=>row['CSL Type']==='Not Determined')&&rows.length!==total)
      throw countMismatch();
    const grouped=new Set(rows.map(row=>row.License||'pending:'+row['CSL Legal Name']));
    // The live Achieving search also groups a pending application with an
    // existing licensed card bearing the exact legal name. Reconcile only
    // that observed relationship; distinct issued licenses stay distinct.
    // Every card still travels to master matching/status selection.
    const licensedNames=new Set(rows.filter(row=>row.License).map(row=>row['CSL Legal Name']));
    const registrationGroups=new Set(rows.filter(row=>row.License||!licensedNames.has(row['CSL Legal Name']))
      .map(row=>row.License||'pending:'+row['CSL Legal Name']));
    if(rows.length!==total&&grouped.size!==total&&registrationGroups.size!==total)throw countMismatch();
    return {ok:true,evidence:{state:'NC',query,complete:true,verification_pending:false,
      search_mode:query.search_mode==='ALL_WORDS'?'ALL_WORDS':query.search_mode==='EXACT_MATCH'?'EXACT_MATCH':'STARTS_WITH',total:rows.length,rows},
      diagnostics:rows.length===total?[]:[{phase:'pending-count',displayed:total,cards:rows.length,groups:grouped.size}]};
  }
  function ncProfile(query) {
    if(location.href!==query.url||!/^\/online_services\/search\/charities_profile\/\d+$/.test(location.pathname))throw new Error('REGISTRY_NC_PROFILE_CHANGED');
    const main=document.querySelector('main'),fields=ncLabeled(main,['Name','Status','Registration #','Expiration Date','Last Application Date','Extension End Date','CSL Exemption Type']);
    const application=/^NCAPP-\d+$/.test(query.identifier||'')&&
      query.url===location.origin+'/online_services/search/charities_profile/'+query.identifier.slice(6);
    if(application) {
      const expired=fields.Status==='Expired License'&&/^\d{1,2}\/\d{1,2}\/\d{4}$/.test(fields['Expiration Date']||'');
      if(fields['Registration #']||(!expired&&(!['In-Process','Withdrawn'].includes(fields.Status)||fields['Expiration Date']||fields['Extension End Date'])))
        throw new Error('REGISTRY_NC_PROFILE_INCOMPLETE');
      fields['Registration #']='';
    }
    if(!fields.Name||!fields.Status||fields['Registration #']!==(application?'':query.identifier)||!Object.hasOwn(fields,'Last Application Date'))throw new Error('REGISTRY_NC_PROFILE_INCOMPLETE');
    if(!Object.hasOwn(fields,'Expiration Date')) {
      const undatedActive=/^SL\d+$/.test(query.identifier)&&fields.Status==='Current Active'&&!fields['Extension End Date'];
      const undatedExempt=/^SL\d+$/.test(query.identifier)&&fields.Status==='CSL Exempt'
        &&text(main.querySelector('h1'))==='CSL Exempt Organization'&&!!fields['CSL Exemption Type'];
      if(!application&&!undatedActive&&!undatedExempt&&!/^EX\d+$/.test(query.identifier))throw new Error('REGISTRY_NC_PROFILE_INCOMPLETE');
      fields['Expiration Date']='';
    }
    const addresses=[...main.querySelectorAll('.para-small > .boldSpan')].filter(el=>text(el)==='Address');
    // A completed EX profile explicitly labeled CSL Exempt can omit its
    // entire address block (observed EX009484). Preserve the absence; the
    // master still checks identity and may require a user match decision.
    if(addresses.length===0&&(application||/^EX\d+$/.test(query.identifier)&&fields.Status==='CSL Exempt'||/^SL\d+$/.test(query.identifier)&&fields.Status==='Withdrawn')) {
      fields.Street=fields.City=fields.State=fields.Zip='';
    } else {
      if(addresses.length!==1)throw new Error('REGISTRY_NC_ADDRESS_INCOMPLETE');
      // Read only the nested address block, never outer contact fields.
      const spans=[...addresses[0].parentElement.querySelectorAll(':scope > .para-small > span')].map(text);
      if(spans.length!==4)throw new Error('REGISTRY_NC_ADDRESS_INCOMPLETE');
      [fields.Street,fields.City,fields.State,fields.Zip]=spans;
    }
    fields.profile_url=location.href;
    // Preserve the explicit state exemption basis for the master to interpret
    // together with this exact profile's issued number, standing and dates.
    const links=[...main.querySelectorAll('a[href]')].filter(a=>a.getAttribute('href')===location.pathname.replace('charities_profile','charities_filings'));
    return {ok:true,evidence:{query,complete:true,fields},filings_url:links.length===1?new URL(links[0].getAttribute('href'),location.origin).href:null};
  }
  function ncFilings(query) {
    if(location.href!==query.url.replace('/charities_profile/','/charities_filings/'))throw new Error('REGISTRY_NC_FILINGS_CHANGED');
    const lists=[...document.querySelectorAll('main article section.usa-section--singleEntry > ul')];
    if(lists.length!==1)throw new Error('REGISTRY_NC_FILINGS_INCOMPLETE');
    const nodes=[...lists[0].children];
    if(nodes.length>500)throw new Error('REGISTRY_NC_FILINGS_LIMIT');
    const rows=nodes.map(node=>{
      const type=[...node.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join('').trim();
      // Some filing rows also contain an "Upload an Attachment" link in a
      // second span. It is not a date, and must not invalidate the whole history.
      const dates=[...node.querySelectorAll(':scope > ul > li > span')].filter(el=>!el.querySelector('a'));
      if(node.tagName!=='LI'||!type||dates.length!==1||!/^\d{1,2}\/\d{1,2}\/\d{4}$/.test(text(dates[0])))throw new Error('REGISTRY_NC_FILINGS_INCOMPLETE');
      return {type,date:text(dates[0])};
    });
    return {ok:true,filings:{url:location.href,complete:true,rows}};
  }
  const alHeaders = ['Name','License/Registration#','Status','Registration Type','Issued Date','Expiration Date','Address','City','State','Zip','Print'];
  function alPage() {
    const table = document.querySelector('table.table.table-responsive.table-bordered');
    if (!table || !visible(table)) return null;
    const headers = [...table.querySelectorAll('thead tr:first-child th')].map(text);
    if (JSON.stringify(headers) !== JSON.stringify(alHeaders)) throw new Error('REGISTRY_COLUMNS_CHANGED');
    if ([...table.querySelectorAll('thead input')].some(input=>input.value.trim())) throw new Error('REGISTRY_FILTER_CHANGED');
    const rows = [...table.querySelectorAll('tbody tr.grid_tr')].map(tr=>{
      const cells = [...tr.children];
      if (cells.length !== headers.length || cells.some(el=>el.tagName !== 'TD')) throw new Error('REGISTRY_ROW_CHANGED');
      return cells.map((el,i)=>i===10?'':text(el));
    });
    const number = id => { const s=text(document.getElementById(id)); if (!/^\d+$/.test(s)) throw new Error('REGISTRY_PAGINATION_INCOMPLETE'); return Number(s); };
    const from=number('pgfrm'),to=number('pgto'),total=number('tot_pgs'),pages=number('totpg');
    const selector=table.querySelector('tfoot select[aria-label="Page"]'),page=Number(selector?.value);
    if (!Number.isInteger(page) || page<1 || page>pages || pages>100 || total>500 || !rows.length || from<1 || to<from
        || to>total || to-from+1!==rows.length || (page===1 && from!==1) || (page===pages && to!==total))
      throw new Error('REGISTRY_PAGINATION_INCOMPLETE');
    return {table,rows,headers,from,to,total,page,pages,selector};
  }
  async function alExpandPage(page, deadline) {
    // Use the registry's public page-size control, not a separate request or
    // a larger time budget. Its published grid supports up to 100 rows.
    const size=page.table.querySelector('tfoot input[aria-label="Page size"][fltr="pageSize"]');
    if (page.pages===1 || !size || !visible(size) || size.disabled) return page;
    const wanted=page.total>50?100:50;
    if (Number(size.value)>=wanted) return page;
    const oldNodes=[...page.table.querySelectorAll('tbody tr.grid_tr')];
    return wait(()=>{
      const table=document.querySelector('table.table.table-responsive.table-bordered');
      const nodes=table?[...table.querySelectorAll('tbody tr.grid_tr')]:[];
      if (!nodes.length || nodes.length===oldNodes.length && nodes.every((r,i)=>r===oldNodes[i])) return null;
      const next=alPage(),fresh=next?.table.querySelector('tfoot input[aria-label="Page size"][fltr="pageSize"]');
      if (!next || !fresh || Number(fresh.value)!==wanted) return null;
      if (next.total!==page.total) throw new Error('REGISTRY_TOTAL_CHANGED');
      if (next.page!==1 || next.from!==1 || next.pages!==Math.ceil(page.total/wanted)
          || next.rows.length!==Math.min(wanted,page.total)) return null;
      return next;
    },Math.max(1,deadline-Date.now()),{action:()=>set(size,String(wanted))});
  }
  let alVerificationImage = null;
  function alImagePixels() {
    const image=document.getElementById('imgcap');
    if (!image || image.tagName!=='IMG' || !image.complete
        || image.naturalWidth<20 || image.naturalHeight<10 || image.naturalWidth>600 || image.naturalHeight>300)
      throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
    // The live image's alt text is "Verification Code image"; its accessible
    // name is "Captcha". Bind to the actual state image endpoint, not either
    // presentation label, while retaining same-origin and dimension checks.
    const source=new URL(image.currentSrc || image.src,location.href);
    if (source.origin!==location.origin || source.pathname!=='/online/Captcha.aspx')
      throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
    const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
    canvas.getContext('2d').drawImage(image,0,0);
    const pixels=canvas.toDataURL('image/png');
    if(pixels.length>180000)throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
    return pixels;
  }
  async function alImagePixelsWhenReady(deadline) {
    // A completed HTML document can precede its public verification image,
    // including a replacement image after the state rejects a code. Wait
    // only inside the existing command deadline; never submit a blank code.
    const end=Math.min(deadline,Date.now()+4000);
    while(Date.now()<end) {
      const image=document.getElementById('imgcap');
      if(image?.complete && image.naturalWidth>0 && image.naturalHeight>0)
        return alImagePixels();
      await wfcAwait("content:alImagePixelsWhenReady:1450:6",()=>(new Promise(resolve=>setTimeout(resolve,Math.min(125,Math.max(1,end-Date.now()))))));
    }
    throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
  }
  async function alVerificationRequest(query,deadline) {
    // Only the currently displayed public image is sent to the signed master
    // continuation. Never fetch another image, or forward cookies/form state.
    const alert=document.querySelector('#altdialog');
    if(visible(alert)) {
      if(!/verif|captcha|code/i.test(text(alert)))throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      const ok=[...document.querySelectorAll('.ui-dialog button')].find(b=>visible(b)&&text(b)==='Ok');
      if(!ok)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      ok.click();
      if(visible(alert))throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    }
    const pixels=await wfcAwait("content:alVerificationRequest:1465:17",()=>(alImagePixelsWhenReady(deadline)));
    alVerificationImage={id:crypto.randomUUID(),pixels,name:query.name,created:Date.now()};
    return {state:'AL',query,complete:false,verification_pending:true,
      verification_image:pixels,verification_id:alVerificationImage.id};
  }
  function alApplyVerification(query) {
    const answer=query.verification, pending=alVerificationImage;
    if(!answer || !pending || answer.id!==pending.id || pending.name!==query.name
        || Date.now()-pending.created>45000 || !/^[A-Z0-9]{5,6}$/.test(answer.code)
        || alImagePixels()!==pending.pixels)throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
    // Consume once. The ordinary Search response still decides acceptance.
    alVerificationImage=null;
    set(document.getElementById('ctl00_cntbdy_txt_verify'),answer.code);
  }
  async function alSearch(query, deadline) {
    if (location.pathname !== '/online/Lookups/Business.aspx') throw new Error('REGISTRY_WRONG_ORIGIN');
    const input = id=>document.getElementById('ctl00_cntbdy_'+id);
    // Verification preparation is separate from source-result acceptance.
    if (!input('txt_verify')?.value.trim()) throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
    const oldAlert = document.querySelector('#altdialog');
    if (visible(oldAlert)) {
      // A rejected code remains in the form. Resubmitting it would create a
      // replacement challenge and can invalidate a verification in progress.
      // Leave that dialog for the person verifying; never recycle its code.
      if (/verif|captcha|code/i.test(text(oldAlert))) throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
      const ok=[...document.querySelectorAll('.ui-dialog button')].find(b=>visible(b) && text(b)==='Ok');
      if (!ok) throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      ok.click();
      if (visible(oldAlert)) throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    }
    set(input('txt_linum'),''); set(input('txtcity'),'');
    set(input('ddl_county'),'-1'); set(input('ddl_lictype'),'-1'); set(input('txt_businessname'),query.name);
    const button=input('btn_search');
    if (!button || !visible(button) || button.disabled) throw new Error('REGISTRY_FORM_CHANGED');
    const oldTable=document.querySelector('table.table.table-responsive.table-bordered');
    const oldRows=oldTable?[...oldTable.querySelectorAll('tbody tr.grid_tr')]:[];
    let page=await wfcAwait("content:alSearch:1501:13",()=>(wait(()=>{
      if (input('txt_businessname')?.value!==query.name || input('txt_linum')?.value || input('txtcity')?.value
          || input('ddl_county')?.value!=='-1' || input('ddl_lictype')?.value!=='-1') throw new Error('REGISTRY_FILTER_CHANGED');
      const alert=document.querySelector('#altdialog');
      if (visible(alert)) {
        const message=text(alert).replace(/^[•\s]+/,'');
        if (message==='No Records Found') return {rows:[],headers:alHeaders,total:0};
        if (/verif|captcha|code/i.test(message)) throw new Error('NY_CONNECTOR_AL_VERIFICATION_REQUIRED');
        throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      }
      const table=document.querySelector('table.table.table-responsive.table-bordered');
      const currentRows=table?[...table.querySelectorAll('tbody tr.grid_tr')]:[];
      if (!table || (table===oldTable && currentRows.length===oldRows.length && currentRows.every((r,i)=>r===oldRows[i]))) return null;
      return alPage();
    // The old alert is dismissed before submission, and positive grids must
    // contain fresh nodes plus complete row/count evidence. A document-wide
    // settling timer adds no freshness guarantee and can be starved by
    // unrelated mutations or hidden-page timer throttling.
    },Math.max(1,deadline-Date.now()),{action:()=>button.click()})));
    if (!page.total) return {state:'AL',query,complete:true,verification_pending:false,headers:alHeaders,rows:[],total:0};
    page=await wfcAwait("content:alSearch:1521:9",()=>(alExpandPage(page,deadline)));
    const rows=[...page.rows]; let current=page;
    while (current.page < current.pages) {
      if (Date.now()>=deadline) throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      const target=current.page+1,priorEnd=current.to;
      if (![...current.selector.options].some(o=>o.value===String(target))) throw new Error('REGISTRY_PAGINATION_INCOMPLETE');
      const oldNodes=[...current.table.querySelectorAll('tbody tr.grid_tr')];
      current=await wfcAwait("content:alSearch:1528:14",()=>(wait(()=>{
        // The selector changes immediately, before the final page's rows and
        // counters. Reject stale rows only after observing a fresh page, so
        // this normal intermediate state cannot fail strict final-page checks.
        const pendingTable=document.querySelector('table.table.table-responsive.table-bordered');
        const pendingNodes=pendingTable?[...pendingTable.querySelectorAll('tbody tr.grid_tr')]:[];
        if (!pendingNodes.length || pendingNodes.length===oldNodes.length && pendingNodes.every((r,i)=>r===oldNodes[i])) return null;
        const next=alPage();
        if (!next || next.page!==target || next.from!==priorEnd+1) return null;
        const nodes=[...next.table.querySelectorAll('tbody tr.grid_tr')];
        if (nodes.length===oldNodes.length && nodes.every((r,i)=>r===oldNodes[i])) return null;
        if (next.total!==page.total || next.pages!==page.pages) throw new Error('REGISTRY_TOTAL_CHANGED');
        return next;
      // Fresh nodes, consecutive boundaries, exact counts and the same total
      // establish page completion. An extra settling timer per page adds
      // background-tab throttling without providing additional evidence.
      },Math.max(1,deadline-Date.now()),{action:()=>set(current.selector,String(target))})));
      rows.push(...current.rows);
    }
    // Some public Private Foundation rows have no license number. Preserve
    // those rows for master identity review; blank numbers are not duplicate
    // licenses. Repeated numbered credentials or identical rows still fail.
    const numbered=rows.filter(r=>r[1]).map(r=>r[1]);
    if (rows.length!==page.total || (() => {const cores=new Map();return rows.some(r=>{if(!r[1])return false;const core=r.slice(0,6),prior=cores.get(r[1]);if(prior&&JSON.stringify(prior)!==JSON.stringify(core)&&!(['Commercial Co-Venturer','Commercial Telephone Seller','Health Studio','Professional Fundraiser'].includes(prior[3])&&[0,1,3,4].every(i=>prior[i]===core[i])))return true;cores.set(r[1],core);return false;});})()
        || new Set(rows.map(r=>JSON.stringify(r))).size!==rows.length) throw new Error('REGISTRY_TOTAL_CHANGED');
    return {state:'AL',query,complete:true,verification_pending:false,headers:page.headers,rows,total:page.total};
  }
  function nvInteractiveModeForm() {
    const combo=[...document.querySelectorAll('[role="combobox"]')].filter(el=>el.querySelector('select[name="data[searchType]"]'));
    const buttons=[...document.querySelectorAll('button')].filter(el=>text(el)==='Search' && visible(el) && !el.disabled);
    if(combo.length!==1 || buttons.length!==1 || combo[0].getAttribute('aria-disabled')==='true')return false;
    const select=combo[0].querySelector('select[name="data[searchType]"]');
    if(select.disabled || ![...select.options].some(o=>o.value==='STARTS_WITH' && !o.disabled))return false;
    const controls=[combo[0],document.querySelector('input[id$="-entityName"]'),buttons[0]];
    return controls.every(el=>{
      if(!el || el.disabled || !visible(el))return false;
      const r=el.getBoundingClientRect();
      const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
      return hit && (hit===el || el.contains(hit));
    });
  }
  function nvReadiness() {
    const tab=[...document.querySelectorAll('[role="tab"]')].find(el=>text(el)==='Business');
    return {
      document_loaded:document.readyState!=='loading',
      search_route:location.hash.includes('screen=external-GenericFilingsSearch&tabRoute=business'),
      business_selected:tab?.getAttribute('aria-selected')==='true',
      loader_clear:![...document.querySelectorAll('.app-loader-pane .circle-loader')].some(visible),
      inputs_present:['entityName','entityNumber','nvBusinessId'].every(s=>document.querySelector(`input[id$="-${s}"]`)),
      search_mode_selected:nvStartsWithSelected()||nvSearchModeSelected('EXACT_MATCH'),
      search_enabled:[...document.querySelectorAll('button')].some(el=>text(el)==='Search'&&visible(el)&&!el.disabled)
    };
  }
  let msLastRows=null, msLastPages=null, msLastQuery=null, msLastDiagnostic=null;
  const msChannel='cc-final-four-ms-search-v1';
  const msSignal='cc-final-four-ms-search-observed';
  function msGrid(query) {
    if(document.querySelector('#ContentPlaceHolder1_PortalPageControl1_ctl10_IFSearchControl1_EntityNameTextBox')?.value!==query.name)
      throw new Error('REGISTRY_FILTER_CHANGED');
    const grid=document.querySelector('#kendoSearchResults');
    if(!grid || !visible(grid) || grid.querySelector('.k-loading-mask') || grid.getAttribute('aria-busy')==='true')return null;
    const pager=text(grid.querySelector('.k-pager-info'));
    const count=pager.match(/^(\d+)\s*-\s*(\d+)\s+of\s+(\d+)\s+items$/i);
    const empty=/^(?:No items to display|No Matches Found\.|0\s*-\s*0\s+of\s+0\s+items)$/i.test(pager);
    if(!count&&!empty)return null;
    const rows=[...grid.querySelectorAll('tbody tr[role="row"]')].map(tr=>{
      const cells=[...tr.querySelectorAll('td[role="gridcell"]')].map(text);
      if(cells.length<4 || !/^\d{5,15}$/.test(cells[1]) || !cells[0]
          || !tr.querySelector('a.k-grid-Details'))throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      return {name:cells[0],identifier:cells[1],raw_status:cells[2]};
    });
    const total=empty?0:Number(count[3]);
    const start=empty?0:Number(count[1]),end=empty?0:Number(count[2]);
    if((empty&&rows.length)||(count&&(start<1||end<start||end-start+1!==rows.length||end>total))
        ||total>500||rows.some((row,i)=>rows.slice(0,i).some(prior=>prior.identifier===row.identifier
          &&(prior.name!==row.name||prior.raw_status!==row.raw_status))))
      throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    return {rows,total,start,end};
  }
  function msPageLink(page) {
    return [...document.querySelectorAll('#kendoSearchResults .k-pager-numbers a.k-link[data-page]')]
      .find(link=>Number(link.getAttribute('data-page'))===page&&visible(link));
  }
  async function msCollectPages(query,first,deadline,identifiers) {
    if(first.start!==0&&first.start!==1)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    // Identical same-page repeats require the same current-response proof
    // already required for cross-page repeats; retain raw rows/count/order.
    if(!identifiers && new Set(first.rows.map(row=>row.identifier)).size!==first.rows.length)
      throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    const rows=[...first.rows],pages=new Map(first.rows.map(row=>[row.identifier,1]));
    let current=first,page=1;
    while(current.end<first.total) {
      if(++page>50)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      const link=msPageLink(page);
      if(!link)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      const expectedStart=current.end+1;
      current=await wfcAwait("content:msCollectPages:1605:14",()=>(wait(()=>{
        const shown=msGrid(query);
        if(!shown||shown.start!==expectedStart)return null;
        if(shown.total!==first.total)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        return shown;
      },Math.max(1,deadline-Date.now()),{action:()=>link.click(),settle:300,
        sameCandidate:(a,b)=>a.start===b.start&&JSON.stringify(a.rows)===JSON.stringify(b.rows)})));
      for(const row of current.rows) {
        if(pages.has(row.identifier)) {
          // The public result can repeat an identical filing on another page.
          // Preserve raw rows/count/order; reject any conflicting repeat.
          const prior=rows.find(item=>item.identifier===row.identifier);
          if(!identifiers||!prior||prior.name!==row.name||prior.raw_status!==row.raw_status)
            throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        } else pages.set(row.identifier,page);
        rows.push(row);
      }
    }
    if(rows.length!==first.total || (identifiers&&JSON.stringify(rows.map(row=>row.identifier))!==JSON.stringify(identifiers)))
      throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    return {rows,pages};
  }
  async function msSearch(query,deadline,requireFreshGrid=false,requireConfirmedResponse=false) {
    msLastRows=null;msLastPages=null;msLastQuery=null;
    msLastDiagnostic={visibility:document.visibilityState,ready_state:document.readyState,
      reused_form:requireFreshGrid,grid_rebound:!requireFreshGrid,
      relevant_mutations:0,events:[]};
    if(location.pathname!=='/online/portal/ch/page/charities-search/Portal.aspx'
        ||query?.operation!=='search'||query.state!=='MS')throw new Error('REGISTRY_WRONG_ORIGIN');
    const field=document.querySelector('#ContentPlaceHolder1_PortalPageControl1_ctl10_IFSearchControl1_EntityNameTextBox');
    const button=document.querySelector('#SearchButton');
    if(!field||!visible(field)||!button||!visible(button)||button.disabled)throw new Error('REGISTRY_FORM_CHANGED');
    set(field,query.name);
    const id=crypto.randomUUID();
    let armed=false, response=null, httpFailure='', resolveArm, clickStartedAt=0;
    const armPromise=new Promise(resolve=>{resolveArm=resolve;});
    const onMessage=event=>{
      const message=event.data;
      if(event.source!==window || event.origin!==location.origin || message?.channel!==msChannel
          || message.id!==id)return;
      if(message.kind==='armed' || message.kind==='unavailable') {
        armed=message.kind==='armed';
        resolveArm(armed);
      } else if(armed && message.kind==='started') {
        // The main-world observer sees the exact-name public AJAX request.
        // Record this separately from an unresponsive request or a click that
        // never reached the public search handler; do not alter the result.
        msLastDiagnostic.request_started=true;
        msLastDiagnostic.request_started_ms=clickStartedAt?Date.now()-clickStartedAt:null;
      } else if(armed && message.kind==='success' && Array.isArray(message.identifiers)) {
        response=message.identifiers;
        msLastDiagnostic.response_confirmed=true;
        document.dispatchEvent(new Event(msSignal));
      } else if(armed && ['error','invalid'].includes(message.kind)) {
        msLastDiagnostic.response_error=typeof message.reason==='string'
          ? message.reason:message.kind;
        if(message.reason==='http' && msLastDiagnostic.request_started && Number.isInteger(message.status)) {
          msLastDiagnostic.http_status=message.status;
          httpFailure=(message.status===0 || message.status===408 || message.status===429 || message.status>=500)
            ? 'NY_CONNECTOR_MS_SEARCH_UNAVAILABLE' : 'NY_CONNECTOR_MS_SEARCH_REJECTED';
          if (message.status === 401 || message.status === 403) httpFailure = 'NY_CONNECTOR_MS_SEARCH_DENIED';
          if (!message.retryDirected && (message.status === 0 || message.status === 408 || message.status === 504))
            httpFailure = 'NY_CONNECTOR_MS_SEARCH_INTERRUPTED';
          if (message.retryDirected || message.status === 429) httpFailure = 'NY_CONNECTOR_MS_SEARCH_COOLDOWN';
          document.dispatchEvent(new Event(msSignal));
        }
        if(message.reason==='missing-table' && message.shape && typeof message.shape==='object')
          msLastDiagnostic.response_shape=message.shape;
      }
    };
    window.addEventListener('message',onMessage);
    window.postMessage({channel:msChannel,kind:'arm',id,name:query.name},location.origin);
    const armTimer=setTimeout(()=>resolveArm(false),Math.min(500,Math.max(1,deadline-Date.now())));
    await wfcAwait("content:msSearch:1662:4",()=>(armPromise));
    clearTimeout(armTimer);
    msLastDiagnostic.response_observer=armed;
    let gridRebound=!requireFreshGrid;
    try {
    const found=await wfcAwait("content:msSearch:1667:16",()=>(wait(()=>{
      if(httpFailure)throw new Error(httpFailure);
      if(requireConfirmedResponse && !response)return null;
      const grid=(gridRebound||response)?msGrid(query):null;
      if(!grid || !response || !requireFreshGrid)return grid;
      // A successful request for this exact name must agree with the visible
      // grid. An old empty pager after an AJAX error never meets this test.
      return grid.total===response.length
        &&JSON.stringify(grid.rows.map(row=>row.identifier))===JSON.stringify(response.slice(0,grid.rows.length))
        ?grid:null;
    },Math.max(1,deadline-Date.now()),{
      action:()=>{clickStartedAt=Date.now();msLastDiagnostic.click_dispatched=true;button.click();},settle:300,
      signal:{target:document,type:msSignal},
      // The public page keeps its previous Kendo grid on screen while the
      // next AJAX request runs. Only a new grid render after this click can
      // make a reused-page result complete. An AJAX error leaves the old grid
      // unchanged, so it remains inconclusive rather than a false negative.
      relevant:list=>{
        if(!requireFreshGrid)return true;
        const rendered=list.some(m=>["childList","characterData"].includes(m.type)
          && (m.target.nodeType===1?m.target:m.target.parentElement)
            ?.closest('#kendoSearchResults tbody, #kendoSearchResults .k-pager-info, #kendoSearchResults .k-pager-numbers'));
        if(rendered)msLastDiagnostic.relevant_mutations++;
        gridRebound ||= rendered;
        msLastDiagnostic.grid_rebound=gridRebound;
        return rendered || gridRebound;
      },
      sameCandidate:(a,b)=>a.total===b.total&&JSON.stringify(a.rows)===JSON.stringify(b.rows),
      trace:(event,elapsed)=>msLastDiagnostic.events.push({event,elapsed_ms:elapsed})})));
    const collected=await wfcAwait("content:msSearch:1694:20",()=>(msCollectPages(query,found,deadline,response)));
    msLastDiagnostic.rows=collected.rows.length;
    msLastDiagnostic.pages=Math.max(1,...collected.pages.values());
    msLastRows=collected.rows;msLastPages=collected.pages;msLastQuery=query;
    return {state:'MS',query,complete:true,verification_pending:false,rows:collected.rows,total:found.total};
    } finally {
      msLastDiagnostic.request_started=msLastDiagnostic.request_started===true;
      msLastDiagnostic.field_still_matches=field.value===query.name;
      msLastDiagnostic.button_disabled=button.disabled;
      msLastDiagnostic.grid_present=!!document.querySelector('#kendoSearchResults');
      window.removeEventListener('message',onMessage);
    }
  }
  async function msRevealPage(query,target,deadline) {
    // Kendo shows ten numbered links at a time. Follow its existing group
    // links when a retained record is on an earlier/later group.
    for(let step=0;step<50&&Date.now()<deadline;step++) {
      const exact=msPageLink(target);if(exact)return exact;
      const candidates=[...document.querySelectorAll('#kendoSearchResults .k-pager-numbers a.k-link[data-page]')]
        .filter(visible).map(link=>({link,page:Number(link.getAttribute('data-page'))}))
        .filter(x=>Number.isInteger(x.page)&&x.page>=1&&x.page<=50)
        .sort((a,b)=>Math.abs(a.page-target)-Math.abs(b.page-target));
      const choice=candidates[0],before=msGrid(query);
      if(!choice||!before)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      await wait(()=>{const shown=msGrid(query);return shown&&shown.total===before.total&&shown.start!==before.start?shown:null;},
        Math.max(1,deadline-Date.now()),{action:()=>choice.link.click(),settle:300,
          sameCandidate:(a,b)=>a.start===b.start&&JSON.stringify(a.rows)===JSON.stringify(b.rows)});
    }
    throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
  }
  let msDocumentRequest=null;
  async function msDetail(query,deadline) {
    if(query?.operation!=='detail'||query.state!=='MS'||!Array.isArray(msLastRows)
        ||!msLastRows.some(row=>row.identifier===query.identifier))throw new Error('REGISTRY_COMMAND_INVALID');
    const page=msLastPages?.get(query.identifier);
    if(!page||!msLastQuery)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    if(![...document.querySelectorAll('#kendoSearchResults tbody tr[role="row"]')]
          .some(r=>text(r.querySelector('td[role="gridcell"]:nth-child(2)'))===query.identifier)) {
      const link=await msRevealPage(msLastQuery,page,deadline);
      if(!link)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      await wfcAwait("content:msDetail:1716:6",()=>(wait(()=>{
        const shown=msGrid(msLastQuery);
        return shown?.rows.some(row=>row.identifier===query.identifier)?shown:null;
      },Math.max(1,deadline-Date.now()),{action:()=>link.click(),settle:300,
        sameCandidate:(a,b)=>a.start===b.start&&JSON.stringify(a.rows)===JSON.stringify(b.rows)})));
    }
    const rows=[...document.querySelectorAll('#kendoSearchResults tbody tr[role="row"]')];
    const row=rows.find(r=>text(r.querySelector('td[role="gridcell"]:nth-child(2)'))===query.identifier);
    const link=row?.querySelector('a.k-grid-Details');
    if(!link||!visible(link))throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    const detailStart=Date.now();
    msDocumentRequest={identifier:query.identifier,start:performance.now()};
    const observation={phase:'before-click',click_dispatched:false,checks:0};
    msLastDiagnostic={...msLastDiagnostic,detail:observation};
    const transportEvent='cc-ms-selected-detail-transport';
    let transport=null, retryTimer, waitingForTransfer=false;
    const transportChanged=event=>{
      if(event.detail==='started')observation.request_started=true;
      if(event.detail==='settled'){
        observation.response_finished=true;
        if(waitingForTransfer && !observation.retried){
          waitingForTransfer=false;
          clearTimeout(retryTimer);
          retryTimer=setTimeout(retryMissingDetail,300);
        }
      }
      if(event.detail==='pending'||event.detail==='idle')transport=event.detail;
    };
    document.addEventListener(transportEvent,transportChanged);
    function retryMissingDetail() {
      if(observation.retried || Date.now()+1000>=deadline || msDocumentRequest?.identifier!==query.identifier)return false;
      const panel=document.querySelector('#printDiv1');
      if(panel && visible(panel))return false;
      if(!link.isConnected || !visible(link) || text(row.cells[1])!==query.identifier)return false;
      transport=null;
      document.dispatchEvent(new Event(transportEvent+'-probe'));
      waitingForTransfer=transport==='pending';
      if(transport!=='idle')return false;
      observation.retried=true;
      observation.retry_elapsed_ms=Date.now()-detailStart;
      observation.empty_response=false;
      link.click();
      return true;
    }
    const emptyDetail = new PerformanceObserver(list=>{
      const request=list.getEntries().find(entry=>entry.startTime>=msDocumentRequest.start
        && entry.initiatorType==='xmlhttprequest' && entry.responseStatus===200
        && entry.transferSize>0 && entry.decodedBodySize===0 && entry.encodedBodySize===0
        && entry.name.startsWith(location.origin+'/online/portal/ch/page/charities-search/~/ViewXSLTFileByName.aspx?providerName=CH_EntityBasedFilingDetails&FilingId='));
      if(request){observation.empty_response=true;document.dispatchEvent(new Event(msSignal));}
    });
    emptyDetail.observe({entryTypes:['resource']});
    try {
    const result=await wfcAwait("content:msDetail:1726:17",()=>(wait(()=>{
      observation.checks++;observation.elapsed_seconds=(Date.now()-detailStart)/1000;
      observation.visibility=document.visibilityState;
      const panel=document.querySelector('#printDiv1');
      observation.panel_present=!!panel;observation.panel_visible=!!panel&&visible(panel);
      const modal=document.querySelector('#modalwindow');
      observation.empty_dialog=!panel&&!!modal&&visible(modal)&&!text(modal);
      if(observation.empty_dialog && observation.empty_response && !retryMissingDetail())throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      if(!panel||!visible(panel)){observation.phase=panel?'panel-hidden':'panel-absent';return null;}
      const fields={};
      for(const tr of panel.querySelectorAll('tr')) {
        const label=tr.querySelector('td.infoText');
        if(label&&tr.cells.length>=2)fields[text(label).replace(/:$/,'')]=text(tr.cells[1]);
      }
      const name=text(panel.querySelector('font'));
      observation.number_matches=fields['Filing Number']===query.identifier;
      observation.name_present=!!name;observation.status_present=!!fields['Filing Status'];
      observation.field_labels=Object.keys(fields).slice(0,20).map(x=>x.slice(0,80));
      if(!observation.number_matches||!name||!fields['Filing Status']) {
        observation.phase=!observation.number_matches?'number-mismatch':!name?'name-absent':'status-absent';return null;
      }
      const matched=msLastRows.find(r=>r.identifier===query.identifier);
      observation.name_matches=name.toLowerCase()===matched.name.toLowerCase();
      if(!observation.name_matches){observation.phase='name-mismatch';throw new Error('REGISTRY_DETAIL_CHANGED');}
      observation.phase='ready';
      return {query,complete:true,fields:{Name:name,'Filing Number':fields['Filing Number'],
        'Filing Status':fields['Filing Status'],'Expiration Date':fields['Expiration Date']||'',
        'Registered Name':fields['Registered Name']||'',
        'Public Text':String(panel.innerText||'').slice(0,12000)},
        source_url:'https://charities.sos.ms.gov/online/portal/ch/page/charities-search/Portal.aspx'};
    },Math.max(1,deadline-Date.now()),{signal:{target:document,type:msSignal},action:()=>{
      observation.click_dispatched=true;
      link.click();
      retryTimer=setTimeout(()=>{
        if(retryMissingDetail())document.dispatchEvent(new Event(msSignal));
      },Math.max(1,(deadline-Date.now())/2));
    }})));
    return result;
    } finally {clearTimeout(retryTimer);emptyDetail.disconnect();document.removeEventListener(transportEvent,transportChanged);}
  }
  function ncPublishedProfileError() {
    if(!NC || document.readyState!=='complete'
        || !/^\/online_services\/search\/charities_profile\/\d+$/.test(location.pathname))return false;
    const main=document.querySelector('main');
    return text(main?.querySelector('h1'))==='Warning'
      && [...(main?.querySelectorAll('h4')||[])].some(el=>text(el)==='Something went wrong')
      && text(main).includes("A problem occured on our end and we could't process your request.");
  }
  function gaFormReadiness() {
    const profession=[...document.querySelectorAll('select')].find(el=>[...el.options].some(o=>text(o)==='Charities'));
    const option=profession && [...profession.options].find(o=>text(o)==='Charities');
    const name=document.querySelector('#t_web_lookup__full_name');
    const search=[...document.querySelectorAll('input[type="submit"],button')].find(el=>/^(Search)$/i.test(el.value||text(el)));
    return {profession:!!profession && !profession.disabled,
      selected:!!option && profession.value===option.value,
      name:!!name && !name.disabled,search:!!search && !search.disabled && visible(search)};
  }
  // Observation only: no requests, retries, timers, page changes or decisions.
  function ncSourceObservation() {
    try {
      const nav=performance.getEntriesByType('navigation')[0];
      const verification=/^Just a moment/i.test(document.title||'')
        && /Performing security verification|verifies you are not a bot/i.test(text(document.body));
      const out={document_state:document.readyState,verification,
        route:/\/charities_filings\//.test(location.pathname)?'filings':/\/charities_profile\//.test(location.pathname)?'profile':'search',
        source_status:Number.isInteger(nav?.responseStatus)&&nav.responseStatus>=100&&nav.responseStatus<=599?nav.responseStatus:0};
      for(const key of ['requestStart','responseStart','responseEnd','domInteractive','loadEventEnd'])
        if(Number.isFinite(nav?.[key])&&nav[key]>=0)out[key+'_ms']=Math.round(nav[key]);
      return out;
    }catch{return null;}
  }
  function registryDocumentReady() {
    if (document.readyState === 'loading') return false;
    if (AL) {
      const input=id=>document.getElementById('ctl00_cntbdy_'+id);
      const image=document.getElementById('imgcap'),button=input('btn_search');
      return location.pathname==='/online/Lookups/Business.aspx' && document.readyState==='complete'
        && !!input('txt_businessname') && !!input('txt_verify') && !!button
        && visible(button) && !button.disabled && !!image && image.complete
        && image.naturalWidth>=20 && image.naturalHeight>=10;
    }
    if(MS)return location.pathname==='/online/portal/ch/page/charities-search/Portal.aspx'
      && !!document.querySelector('#ContentPlaceHolder1_PortalPageControl1_ctl10_IFSearchControl1_EntityNameTextBox')
      && !!document.querySelector('#SearchButton');
    if(NM)return location.pathname.endsWith('/CharityDetail.aspx')
      ? !!document.querySelector('#MainContent_GridViewStatuses')
      : !!document.querySelector('#MainContent_TextBoxFEIN') && !!document.querySelector('#MainContent_ButtonSearch');
    if (TN) return !!document.querySelector('input[id^="Name_"]')
      && [...document.querySelectorAll('button[id^="Search_"]')].some(el=>visible(el)&&!el.disabled&&text(el)==='Search');
    if (GA && location.pathname==='/verification/Search.aspx') {
      const form=gaFormReadiness();
      return document.readyState==='complete' && form.profession && (!form.selected || form.name && form.search);
    }
    // A loaded verification/shell document is not a loaded registry form.
    // Observe normal page readiness; do not operate any human challenge.
    if (NC) {
      if (location.pathname === '/online_services/search/by_title/search_charities') {
        // The HTML form can precede the scripts used by its ordinary inline
        // submit action. Do not acknowledge a click against that partial page.
        if (document.readyState !== 'complete') return false;
        const button=document.querySelector('#SubmitButton'),words=document.querySelector('#Words');
        return !!(document.querySelector('#SearchCriteria') && document.querySelector('#Print')
          && words && [...words.options].some(o=>text(o)==='Starting With') && visible(button) && !button.disabled);
      }
      if (location.pathname === '/online_services/search/Charities_Results')
        return /Records Found:\s*\d+\b/.test(text(document.querySelector('main')));
      if (/\/charities_profile\/\d+$/.test(location.pathname)) {
        if (/Registration\s*#\s*:\s*(SL|EX)\d+/.test(text(document.querySelector('main')))) return true;
        // An unissued In-Process application has no SL/EX number. Require
        // the same complete public profile schema as collection; the master
        // still binds the observed application to the requested identity.
        if (document.readyState !== 'complete') return false;
        try {
          return ncProfile({state:'NC',operation:'detail',url:location.href,
            identifier:'NCAPP-'+location.pathname.split('/').pop()}).ok===true;
        } catch { return false; }
      }
      if (/\/charities_filings\/\d+$/.test(location.pathname))
        return document.querySelectorAll('main article section.usa-section--singleEntry > ul').length===1;
      return false;
    }
    if (NV) {
      // Detail and transitional ORION screens share the public search pathname.
      // A loaded document is not a ready Business search form.
      const ready=nvReadiness();
      return ready.document_loaded && ready.search_route && ready.business_selected && ready.inputs_present && ready.search_enabled
        && ((ready.loader_clear && ready.search_mode_selected) || nvInteractiveModeForm());
    }
    return true;
  }
  function nmSearchPage(q) {
    // Confirm that this postback belongs to the requested search, rather
    // than accepting the preceding page's count while ASP.NET navigates.
    for(const [id,value] of [['CharityName',q.name],['City',''],['Zip',''],['FEIN',q.name?'':q.ein.slice(0,2)+'-'+q.ein.slice(2)]])
      if(document.querySelector('#MainContent_TextBox'+id)?.value!==value)
        throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    if(document.querySelector('#MainContent_DropDownListPageSize')?.value!=='1000')
      throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    const count=text(document.querySelector('#MainContent_LabelRecCount')).match(/^Charities Found:\s*(\d+)$/);
    const grid=document.querySelector('#MainContent_GridView1');
    if(!count||!grid)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    const rows=[...grid.querySelectorAll('a[href*="CharityDetail.aspx?FEIN="]')].map(a=>{
      const match=text(a).match(/^(.*?)\s*\((\d{2}-\d{7})\)$/);
      const url=new URL(a.href);
      if(!match||url.origin!==location.origin||url.pathname!=='/CharitySearch/CharityDetail.aspx'
          ||url.searchParams.get('FEIN')!==match[2])throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
      return {name:match[1].trim(),ein:match[2].replace('-','')};
    });
    const total=Number(count[1]),pages=Math.max(1,Math.ceil(total/1000));
    // Scope to the table containing an actual numbered pager link. The grid
    // also nests record/address tables; their numeric ZIP spans are not pages.
    const pagerLinks=[...grid.querySelectorAll('a')].filter(a=>/^javascript:__doPostBack\('ctl00\$MainContent\$GridView1','Page\$\d+'\)$/.test(a.getAttribute('href')||''));
    const selected=pagerLinks.flatMap(a=>[...a.closest('table').querySelectorAll('span')].map(text)).filter(v=>/^\d+$/.test(v));
    const page=pages===1?1:Number([...new Set(selected)].length===1?selected[0]:NaN);
    if(!Number.isSafeInteger(total)||!Number.isInteger(page)||page<1||page>pages
        ||rows.length!==Math.min(1000,Math.max(0,total-(page-1)*1000))
        ||new Set(rows.map(r=>r.ein)).size!==rows.length)
      throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
    return {ok:true,documentId,evidence:{query:q,complete:pages===1,rows,total},pagination:{page,pages,pageSize:1000}};
  }
  async function handle(m) {
    if(NM) {
      if(m.action==='registry-ready')return {ready:registryDocumentReady(),url:location.href,documentId,
        ...(text(document.querySelector('h1'))==='New Mexico Charity Search'
          && text(document.querySelector('p'))==='We apologize. An unexpected error has occurred. Please try your request again.'
          ? {source_failure:'REGISTRY_NM_SOURCE_ERROR'} : {})};
      const q=m.query;
      if(q?.state!=='NM')throw new Error('REGISTRY_COMMAND_INVALID');
      if(m.action==='registry-nm-registration-document'&&q.operation==='detail') {
        return window.CCNmRegistrationDocument
          ? window.CCNmRegistrationDocument.capture(q,Math.min(m.documentBudgetMs||0,(m.documentDeadline||0)-Date.now()))
          : {document:null,diagnostic:{outcome:'unavailable'}};
      }
      if(m.action==='registry-nm-form'&&q.operation==='search') {
        const size=document.querySelector('#MainContent_DropDownListPageSize');
        if(!size)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        if(size.value!=='1000'){set(size,'1000');return {ok:true,phase:'page-size',documentId};}
        for(const [id,value] of [['CharityName',q.name],['City',''],['Zip',''],['FEIN',q.name?'':q.ein.slice(0,2)+'-'+q.ein.slice(2)]])
          set(document.querySelector('#MainContent_TextBox'+id),value);
        const state=document.querySelector('select[id*="State"]');if(state)state.selectedIndex=0;
        const button=document.querySelector('#MainContent_ButtonSearch');
        if(!button||button.disabled)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        button.click();return {ok:true,documentId};
      }
      if(m.action==='registry-nm-rows'&&q.operation==='search') {
        return nmSearchPage(q);
      }
      if(m.action==='registry-nm-next'&&q.operation==='search') {
        const current=nmSearchPage(q);
        if(m.document!==documentId||m.page!==current.pagination.page+1||m.page>current.pagination.pages)
          throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        const href="javascript:__doPostBack('ctl00$MainContent$GridView1','Page$"+m.page+"')";
        const links=[...document.querySelectorAll('#MainContent_GridView1 a')].filter(a=>a.getAttribute('href')===href);
        if(!links.length)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        links[0].click();return {ok:true,documentId};
      }
      if(m.action==='registry-nm-detail'&&q.operation==='detail') {
        const heading=text(document.querySelector('#MainContent_FormViewCharityDetail_LabelCharityName'));
        const match=heading.match(/^(.*?)\s*\((\d{2}-\d{7})\)$/);
        if(!match||match[2].replace('-','')!==q.identifier||match[1].trim()!==q.name)
          throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        const history=document.querySelector('#MainContent_GridViewStatuses');
        const financials=document.querySelector('#MainContent_GridViewFinancials');
        if(!history||!financials)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
        // Status evidence remains unchanged. The optional original submitted
        // registration is transported separately, never interpreted as status.
        const historyRows=[...history.rows].slice(1).map(r=>{
          if(r.cells.length!==3)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
          return [...r.cells].map(text);
        });
        const periods=[...financials.rows].slice(1).map(r=>{
          const value=text(r.cells[0]);
          const period=value.match(/^(20\d{2})\s+(\d{1,2}\/\d{1,2}\/\d{4})\s*-\s*(\d{1,2}\/\d{1,2}\/\d{4})\b/);
          if(!period)throw new Error('REGISTRY_RESPONSE_INCOMPLETE');
          return {tax_year:Number(period[1]),period_start:period[2],period_end:period[3]};
        });
        return {ok:true,evidence:{query:q,complete:true,name:match[1].trim(),ein:q.identifier,
          history_rows:historyRows,financial_periods:periods}};
      }
      throw new Error('REGISTRY_COMMAND_INVALID');
    }
    if (MS && m.action==='registry-ms') {
      const deadline=Date.now()+Math.min(30000,Number.isFinite(m.budgetMs)&&m.budgetMs>0?m.budgetMs:30000);
      const evidence=m.query?.operation==='search'
        ?await wfcAwait("content:handle:1867:9",()=>(msSearch(m.query,deadline,m.requireFreshGrid===true,m.requireConfirmedResponse===true))):await wfcAwait("content:handle:1867:68",()=>(msDetail(m.query,deadline)));
      return {ok:true,evidence,ms_diagnostic:msLastDiagnostic};
    }
    if (AL && m.action==='registry-al') {
      if (m.query?.state!=='AL' || m.query.operation!=='search') throw new Error('REGISTRY_COMMAND_INVALID');
      const query={state:'AL',operation:'search',name:m.query.name};
      const deadline=Date.now()+Math.min(45000,Number.isFinite(m.budgetMs)&&m.budgetMs>0?m.budgetMs:45000);
      try {
        if(m.query.verification)alApplyVerification(m.query);
        return {ok:true,evidence:await wfcAwait("content:handle:1876:33",()=>(alSearch(query,deadline)))};
      } catch(error) {
        if(error.message!=='NY_CONNECTOR_AL_VERIFICATION_REQUIRED' || !m.automaticVerification)throw error;
        return {ok:true,evidence:await wfcAwait("content:handle:1879:33",()=>(alVerificationRequest(query,deadline)))};
      }
    }
    if (m.action === "registry-ready") return {ready:registryDocumentReady(), url:location.href, documentId,
      ...((NV||NC) ? {page_visibility:document.visibilityState} : {}),
      ...(NV ? {nv_readiness:nvReadiness(),
        nv_startup_unreachable:document.documentElement.hasAttribute('data-cc-nv-config-unavailable')} : {}),
      ...(NC ? {nc_source_observation:ncSourceObservation(),...(ncPublishedProfileError()?{source_failure:'REGISTRY_NC_PROFILE_SOURCE_ERROR'}:{}),verification_pending:/^Just a moment/i.test(document.title||'')
        && /Performing security verification|verifies you are not a bot/i.test(text(document.body)),
        ...(m.query ? {nc_search_idle:ncIdleSearch(m.query),nc_readiness:ncReadiness(m.query)} : {})} : {}),
      ...(TN ? {verification_pending:!!document.querySelector('div[id^="recaptcha_"]') && !registryDocumentReady()} : {})};
    if (NC) {
      if(m.action==='registry-nc-form')return ncForm(m.query);
      if(m.action==='registry-nc-retry')return ncRetry(m.query);
      if(m.action==='registry-nc-rows')return ncRows(m.query,m.budgetMs);
      if(m.action==='registry-nc-profile')return ncProfile(m.query);
      if(m.action==='registry-nc-filings')return ncFilings(m.query);
      throw new Error('REGISTRY_COMMAND_INVALID');
    }
    if (NV && m.action==='registry-nv-next-search') {
      if (m.document !== documentId || !Number.isFinite(m.deadline) || Date.now() >= m.deadline)
        return {ok:false};
      nvObserved.clear(); nvLastSearch=null; nvLastSearchMode='STARTS_WITH';
      nvRequireNewGrid=true;
      await nvReturnSearch(Math.min(m.deadline,Date.now()+3500));
      return {ok:Date.now()<m.deadline && registryDocumentReady(),documentId,url:location.href};
    }
    if (NV && m.action==='registry-nv-return')
      return nvReturnSearch(Date.now()+Math.min(45000,Number.isFinite(m.budgetMs)&&m.budgetMs>0?m.budgetMs:45000));
    if (TN && m.action === 'registry-tn') {
      const cap=m.quietDetail===true && m.query?.operation==='detail'?55000:45000;
      const allowance=Date.now()+Math.min(cap,Number.isFinite(m.budgetMs)&&m.budgetMs>0?m.budgetMs:45000);
      const deadline=m.query?.operation==='search'&&Number.isFinite(m.searchDeadline)
        ?Math.min(allowance,m.searchDeadline):allowance;
      tnLastDiagnostics=[];
      const pendingGrid=m.query?.operation==='search' && typeof m.gridCommand==='string' && m.gridCommand
        && Number.isFinite(m.gridDeadline) && m.gridDeadline>deadline
        ?{name:m.query.name||'',number:m.query.identifier||'',command:m.gridCommand,deadline:Math.min(m.gridDeadline,deadline+15000)}:null;
      const evidence=m.query?.operation==='search'?await wfcAwait("content:handle:1902:51",()=>(tnSearch(m.query,deadline,pendingGrid))):await wfcAwait("content:handle:1902:84",()=>(tnDetail(m.query,deadline,m.quietDetail===true)));
      return {ok:true,evidence,tn_diagnostics:tnLastDiagnostics};
    }
    if (NV && m.action === 'registry-nv') {
      const maximum=m.query?.operation==='search'?150000:45000;
      const deadline = Date.now() + Math.min(maximum, Number.isFinite(m.budgetMs) && m.budgetMs > 0 ? m.budgetMs : 45000);
      nvDiagnosticId=typeof m.diagnosticId==='string' && /^[a-zA-Z0-9_-]{16,80}$/.test(m.diagnosticId)?m.diagnosticId:null;
      const returnDiagnostic = {replay_clicks:0};
      try {
        const evidence = m.query?.operation === 'search' ? await wfcAwait("content:handle:1910:59",()=>(nvSearch(m.query,deadline))) : m.resumeDetail===true && m.skipHistory===true ? await wfcAwait("content:nvResumeDetail",()=>nvResumeDetail(m.query,deadline)) : await wfcAwait("content:handle:1910:94",()=>(nvDetail(m.query,deadline,{skipHistory:m.skipHistory===true,returnDiagnostic})));
        // Piggyback only this completed detail's metadata. Failure to collect
        // optional pixels must never change the successful registry evidence.
        let nv_snapshot_metadata;
        if(m.includeSnapshotMetadata===true&&m.query?.operation==='detail'&&nvDiagnosticId&&evidence?.complete===true) {
          try {nv_snapshot_metadata=await wfcAwait("content:handle:1915:36",()=>(snapshotNvAfterVisualReady(m.query,nvDiagnosticId,deadline,m.captureDeadline)));} catch {}
        }
        return {ok:true,evidence,...(nv_snapshot_metadata?{nv_snapshot_metadata}:{}),
          ...(returnDiagnostic.result ? {nv_readiness:{return_to_results:returnDiagnostic}} : {})};
      } catch (error) {
        if (returnDiagnostic.result) error.nvReturnDiagnostic = returnDiagnostic;
        throw error;
      } finally {nvDiagnosticId=null;}
    }
    if (m.action === "registry-il" && IL) {
      const diagnostics = [];
      try { return {ok:true, evidence:await wfcAwait("content:handle:1922:38",()=>(illinois(m.query, entry => { if (diagnostics.length < 32) diagnostics.push(entry); }, [0,12000].includes(m.formWaitMs) ? m.formWaitMs : 45000))), diagnostics}; }
      catch (error) { error.diagnostics = diagnostics; throw error; }
    }
    if (!GA) throw new Error("REGISTRY_WRONG_ORIGIN");
    if (m.action === "registry-ga-form") {
      const readiness=gaFormReadiness();
      if(!readiness.profession || readiness.selected && (!readiness.name || !readiness.search))
        return {ok:false,phase:'form-not-ready',controls:readiness};
      const profession = [...document.querySelectorAll("select")].find(el=>[...el.options].some(o=>text(o)==="Charities"));
      if (!profession) throw new Error("REGISTRY_FORM_CHANGED");
      const option = [...profession.options].find(o=>text(o)==="Charities");
      if (profession.value !== option.value) { setTimeout(()=>set(profession,option.value), 0); return {ok:true, phase:"profession"}; }
      const name = document.querySelector("#t_web_lookup__full_name");
      set(name, m.query.orgName + "*");
      // New search navigation starts from a fresh blank form, no old filters.
      const search = [...document.querySelectorAll('input[type="submit"],button')].find(el=>/^(Search)$/i.test(el.value || text(el)));
      if (!search) throw new Error("REGISTRY_SEARCH_CHANGED");
      setTimeout(()=>search.click(), 0); return {ok:true, phase:"submitted"};
    }
    if (m.action === "registry-ga-rows") {
      const result = gaRows();
      if (!result) {
        const body = document.body.innerText;
        if (/No records found/i.test(body) && location.pathname === "/verification/SearchResults.aspx") return {ok:true, rows:[], page:1, next:false};
        throw new Error("REGISTRY_RESULTS_INCOMPLETE");
      }
      return {ok:true,...result,public_page_text:text(document.querySelector("#datagrid_results"))};
    }
    if (m.action === "registry-ga-visible-selection") {
      if(location.pathname!=="/verification/SearchResults.aspx"||m.document_id!==documentId
          ||!Array.isArray(m.rows)||m.rows.length>100||!m.selected
          ||typeof m.public_page_text!=="string"||!m.public_page_text||m.public_page_text.length>20000
          ||text(document.querySelector("#datagrid_results"))!==m.public_page_text)return {ok:false};
      const current=gaRows();
      if(!current||current.page!==m.page||JSON.stringify(current.rows)!==JSON.stringify(m.rows))return {ok:false};
      const found=current.rows.filter(row=>JSON.stringify(row)===JSON.stringify(m.selected));
      return found.length===1?{ok:true,document_id:documentId,row:found[0]}:{ok:false};
    }
    if (m.action === "registry-ga-next") {
      const table=document.querySelector("#datagrid_results"), pager=[...table.querySelectorAll(":scope > tbody > tr")].at(-1);
      const link=[...pager.querySelectorAll("a")].find(a=>text(a)===String(m.page));
      if (!link) throw new Error("REGISTRY_PAGINATION_INCOMPLETE");
      const id=crypto.randomUUID();
      return new Promise(resolve=>{
        const receive=event=>{
          const r=event.data;
          if(event.source!==window || event.origin!==location.origin || r?.channel!=='cc-final-four-ga-pager-v1' || r.direction!=='response' || r.id!==id)return;
          clearTimeout(timer);window.removeEventListener('message',receive);resolve({ok:r.ok===true});
        };
        const timer=setTimeout(()=>{window.removeEventListener('message',receive);resolve({ok:false});},3000);
        window.addEventListener('message',receive);
        window.postMessage({channel:'cc-final-four-ga-pager-v1',direction:'request',id,page:m.page},location.origin);
      });
    }
    if (m.action === "registry-ga-detail") {
      // Serialize only public primary-license spans. Never forward forms,
      // viewstate, cookies, CAPTCHA data or associated paid-solicitor licenses.
      const all=[...document.querySelectorAll('span[id]')];
      const boundary=document.querySelector('#more_details');
      const spans=all.filter(el=>/^_ctl\d+__ctl\d+_(full_name|license_no|profession|license_type|status|issue_date|expiry|last_ren)$/.test(el.id) && (!boundary || !!(el.compareDocumentPosition(boundary)&Node.DOCUMENT_POSITION_FOLLOWING)));
      const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
      const body=spans.map(el=>`<span id="${el.id}">${escape(text(el))}</span>`).join('');
      // A blank identifier is a real legacy exemption, but requires the
      // selected public name. Master validates its explicit exemption fields.
      if (!body || (m.query.identifier ? !body.includes(m.query.identifier) : !m.query.record_name || !spans.some(el=>el.id.endsWith('_full_name') && text(el)===m.query.record_name))) {
        const error=new Error('REGISTRY_DETAIL_INCOMPLETE');
        error.ga_detail={field_count:spans.length,
          identifier_present:!!m.query.identifier&&body.includes(m.query.identifier),
          name_present:spans.some(el=>el.id.endsWith('_full_name')&&!!text(el)),
          legacy_name_matches:!m.query.identifier&&!!m.query.record_name&&spans.some(el=>el.id.endsWith('_full_name')&&text(el)===m.query.record_name),
          ready_state:document.readyState,
          server_error:/Server Error in|Runtime Error/i.test(document.title||''),
          path:location.pathname};
        throw error;
      }
      return {ok:true,evidence:{query:m.query,complete:true,body}};
    }
    throw new Error("REGISTRY_COMMAND_INVALID");
  }
  let snapshotScroll=null;
  function snapshotDialog(query) {
    const tn=TN&&query?.state==='TN'&&query.operation==='detail'&&/^CO\d+$/.test(query.identifier||'');
    const il=IL&&query?.state==='IL'&&/^\d{8}$/.test(query.identifier||'');
    if(!tn&&!il)return null;
    const dialog=document.querySelector('#KendoWindowLevel1');
    if(!visible(dialog)||![...dialog.querySelectorAll('h4')].some(el=>text(el)==='CO Number: '+query.identifier))return null;
    return dialog;
  }
  function tnSnapshotFinancialProof(dialog) {
    // Read only: never expand a panel or change the source while checking an image.
    const links=[...dialog.querySelectorAll('#DetailsTabStrip > li > a')]
      .filter(el=>/^Financials \(\d+\)$/.test(text(el)));
    if(links.length!==1 || dialog.querySelector('[aria-busy="true"],.k-loading-mask,.k-loading-image'))return null;
    const count=Number(text(links[0]).match(/\((\d+)\)/)[1]);
    const table=dialog.querySelector('#DetailsTabStrip-1 table[role="grid"]');
    const columns=[...(table?.querySelectorAll('thead th')||[])].map(text);
    const rows=[...(table?.querySelectorAll('tbody > tr')||[])];
    const index=columns.indexOf('Fiscal Year End');
    if(count>500 || index<0 || columns.filter(c=>c==='Fiscal Year End').length!==1
        || rows.length!==count || rows.some(row=>row.children.length!==columns.length))return null;
    return JSON.stringify({financial_count:count,financial_periods:rows.map(row=>text(row.children[index]))});
  }
  function snapshotSummaryFields(dialog) {
    if(!dialog)return null;
    const labels=IL?['Status','CO Number','FEIN','Registration Date','Annual Report Due Date']:
      ['Status','CO Number','Registration Date','Expiration Date'];
    const title=dialog.querySelector('h2'),headings=[...dialog.querySelectorAll('h4')];
    if(!title||!text(title))return null;
    const fields=[title];
    for(const label of labels) {
      const found=headings.filter(el=>text(el).startsWith(label+':'));
      if(TN && label==='Expiration Date' && found.length===0) {
        const proof=tnAbsentDetailProof;
        if(proof?.dialog!==dialog || tnObserved.get(proof.selected.identifier)!==proof.selected
            || (proof.financial===null?!tnConfirmedAbsentFinancials(dialog,proof.selected):tnSnapshotFinancialProof(dialog)!==proof.financial)
            || JSON.stringify(tnFields(proof.selected))!==proof.fields)return null;
        continue;
      }
      if(IL && ['Annual Report Due Date','FEIN'].includes(label) && found.length===0) {
        // The source can explicitly finish without this optional date label.
        if(document.readyState!=='complete' || !dialog.querySelector('#DetailsTabStrip')
            || [...dialog.querySelectorAll('[aria-busy="true"],.k-loading-mask,.k-loading-image')].some(visible))return null;
        continue;
      }
      if(found.length!==1)return null;
      if(['Status','CO Number','FEIN'].includes(label)&&!text(found[0]).slice(label.length+1).trim())return null;
      fields.push(found[0]);
    }
    return fields;
  }
  function snapshotSummaryPlan(dialog) {
    const fields=snapshotSummaryFields(dialog);
    if(!fields)return [];
    const origin=dialog.getBoundingClientRect().top-dialog.scrollTop;
    const end=Math.max(...fields.map(el=>el.getBoundingClientRect().bottom))-origin;
    return end<=dialog.clientHeight-16?['top']:['top','expiration'];
  }
  function snapshotSummaryPainted(el) {
    for(let node=el;node;node=node.parentElement) {
      const style=getComputedStyle(node);
      if(style.display==='none'||['hidden','collapse'].includes(style.visibility)||Number(style.opacity)<0.999)return false;
    }
    return visible(el);
  }
  function snapshotFinancialCell(dialog) {
    if(!dialog)return null;
    const table=dialog.querySelector('#DetailsTabStrip-1 table');
    if(!table)return null;
    const headers=[...table.querySelectorAll('thead th')],index=headers.findIndex(el=>text(el)==='Fiscal Year End');
    if(index<0||!visible(headers[index]))return null;
    const cells=[...table.querySelectorAll('tbody tr')].map(row=>row.children[index]).filter(visible);
    const dated=cells.map(cell=>({cell,date:text(cell).match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/)}))
      .filter(item=>item.date).map(item=>({...item,order:Number(item.date[3])*10000+Number(item.date[1])*100+Number(item.date[2])}));
    return dated.sort((a,b)=>b.order-a.order)[0]?.cell||null;
  }

  // Read/scroll the original selected dialog once per worker observation.
  // Scheduling stays in the extension worker, outside hidden-page timer clamps.
  let snapshotWorkerView=null;
  function snapshotWorkerObservedView(m) {
    if(!(IL||TN)||!['top','expiration','financial'].includes(m.view)
        ||!['prepare','observe'].includes(m.worker_step))return {ok:false};
    const dialog=snapshotDialog(m.query),key=JSON.stringify(m.query);
    if(!dialog||typeof m.command_id!=='string'||!m.command_id||m.command_id.length>200)return {ok:false};
    if(m.worker_step==='prepare') {
      if(m.view==='top') {
        snapshotScroll={dialog,command:m.command_id,top:dialog.scrollTop};
      }
      if(snapshotScroll?.dialog!==dialog||snapshotScroll.command!==m.command_id)return {ok:false};
      const financial=m.view==='financial'?snapshotFinancialCell(dialog):null;
      const header=financial?[...dialog.querySelector('#DetailsTabStrip-1 table').querySelectorAll('thead th')].find(el=>text(el)==='Fiscal Year End'):null;
      const showHeader=visible(header)&&financial.getBoundingClientRect().bottom-header.getBoundingClientRect().top<=dialog.clientHeight-32;
      const target=m.view==='expiration'?[...dialog.querySelectorAll('h4')].find(el=>/^Status:/.test(text(el))):financial?(showHeader?header:financial):null;
      if(m.view!=='top'&&!visible(target))return {ok:false};
      dialog.scrollTop=target?dialog.scrollTop+target.getBoundingClientRect().top-dialog.getBoundingClientRect().top-16:0;
      snapshotWorkerView={dialog,key,command:m.command_id,view:m.view,financial,header,showHeader,scroll:dialog.scrollTop};
    }
    const held=snapshotWorkerView;
    if(!held||held.dialog!==dialog||held.key!==key||held.command!==m.command_id
        ||held.view!==m.view||Math.abs(dialog.scrollTop-held.scroll)>1)return {ok:false};
    const ancestors=[];for(let el=dialog;el;el=el.parentElement)ancestors.push(el);
    const opaque=ancestors.every(el=>{const style=getComputedStyle(el);return Number(style.opacity)>=0.999 && style.visibility!=='hidden' && style.visibility!=='collapse' && style.display!=='none';});
    const r=dialog.getBoundingClientRect(),top=Math.max(0,r.top),bottom=Math.min(innerHeight,r.top+dialog.clientHeight);
    const summary=snapshotSummaryFields(dialog);
    if(!summary)return {ok:false};
    const targets=m.view==='expiration'?summary.slice(1):
      held.financial?(held.showHeader?[held.header,held.financial]:[held.financial]):
      snapshotSummaryPlan(dialog).length===1?summary:[summary[0]];
    if(!targets.length)return {ok:false};
    const loading=[...dialog.querySelectorAll('.k-loading-mask,.k-loading-image,[aria-busy="true"]')].some(el=>visible(el)&&getComputedStyle(el).visibility!=='hidden');
    const inView=!loading&&targets.every(el=>{const b=el.getBoundingClientRect();return snapshotSummaryPainted(el)&&b.top>=top&&b.bottom<=bottom&&b.left>=0&&b.right<=innerWidth;});
    const shape=[r.x,r.y,r.width,r.height,dialog.clientHeight,dialog.scrollHeight,dialog.scrollTop,
      ...targets.flatMap(el=>{const b=el.getBoundingClientRect();return [b.x,b.y,b.width,b.height];})].map(x=>Math.round(x)).join(',');
    return {ok:true,view_ready:opaque&&inView,view_shape:shape,view_text:targets.map(text).join('\n'),view_protocol:'worker-settle-1',...((IL||TN)?{summary_views:snapshotSummaryPlan(dialog)}:{}),...((IL||TN)?{il_view_probe:{view:m.view,opaque,in_view:inView,viewport:[innerWidth,innerHeight],dialog:[r.x,r.y,r.width,r.height,dialog.clientHeight,dialog.scrollTop].map(Math.round),targets:targets.map(el=>{const b=el.getBoundingClientRect();return [b.left,b.top,b.right,b.bottom].map(Math.round);})}}:{})};
  }

  async function snapshotView(m) {
    if(NV)return snapshotNvView(m);
    if(MS)return snapshotMsView(m);
    if(m.worker_step!==undefined)return snapshotWorkerObservedView(m);
    const ilObservation=IL?{view:m.view,samples:0,stable:0,opaque:null,shape_changes:0}:null;
    const observedReply=(ok,reason)=>ilObservation?{ok,il_view_observation:{...ilObservation,reason}}:{ok};
    const dialog=snapshotDialog(m.query);
    if(!dialog||typeof m.command_id!=='string'||!m.command_id||m.command_id.length>200)return observedReply(false,'dialog-or-command');
    if(m.view==='restore') {
      if(snapshotScroll?.dialog!==dialog||snapshotScroll.command!==m.command_id)return observedReply(false,'restore-binding');
      dialog.scrollTop=snapshotScroll.top;
      snapshotScroll=null;snapshotWorkerView=null;return observedReply(true,'restored');
    }
    if(!['top','expiration','financial'].includes(m.view))return observedReply(false,'invalid-view');
    if(IL&&m.view==='top') {
      // Capture the original Kendo window after its natural opening animation.
      // Do not change source CSS or extend the worker's capture/state deadline.
      const end=Date.now()+400;let previous=null,stable=0,ready=false;
      while(Date.now()<end) {
        if(snapshotDialog(m.query)!==dialog)return observedReply(false,'dialog-changed');
        const ancestors=[];for(let el=dialog;el;el=el.parentElement)ancestors.push(el);
        const opaque=ancestors.every(el=>Number(getComputedStyle(el).opacity)>=0.999);
        const r=dialog.getBoundingClientRect();
        const shape=[r.x,r.y,r.width,r.height,dialog.clientHeight,dialog.scrollHeight].map(v=>Math.round(v)).join(',');
        ilObservation.samples++;
        if(previous!==null&&shape!==previous)ilObservation.shape_changes++;
        ilObservation.opaque=opaque;
        stable=opaque&&shape===previous?stable+1:0;previous=shape;
        ilObservation.stable=stable;
        if(stable>=2){ready=true;break;}
        await wfcAwait("content:snapshotView:2097:8",()=>(new Promise(resolve=>setTimeout(resolve,40))));
      }
      if(!ready)return observedReply(false,'paint-not-stable');
    }
    if(m.view==='top')snapshotScroll={dialog,command:m.command_id,top:dialog.scrollTop};
    if(snapshotScroll?.dialog!==dialog||snapshotScroll.command!==m.command_id)return observedReply(false,'view-binding');
    const financial=m.view==='financial'?snapshotFinancialCell(dialog):null;
    const header=financial?[...dialog.querySelector('#DetailsTabStrip-1 table').querySelectorAll('thead th')].find(el=>text(el)==='Fiscal Year End'):null;
    const showHeader=visible(header)&&financial.getBoundingClientRect().bottom-header.getBoundingClientRect().top<=dialog.clientHeight-32;
    const target=m.view==='expiration'?[...dialog.querySelectorAll('h4')].find(el=>/^Status:/.test(text(el))):
      m.view==='financial'?(showHeader?header:financial):null;
    if(m.view!=='top'&&!visible(target))return observedReply(false,'target-not-visible');
    dialog.scrollTop=target?dialog.scrollTop+target.getBoundingClientRect().top-dialog.getBoundingClientRect().top-16:0;
    await wfcAwait("content:snapshotView:2110:4",()=>(new Promise(resolve=>setTimeout(resolve,40))));
    const viewportTop=Math.max(0,dialog.getBoundingClientRect().top),viewportBottom=Math.min(innerHeight,dialog.getBoundingClientRect().top+dialog.clientHeight);
    const targets=m.view==='expiration'?[...dialog.querySelectorAll('h4')].filter(el=>(IL?/^(Status|CO Number|Registration Date|Annual Report Due Date|FEIN):/:/^(Status|CO Number|Registration Date|Expiration Date):/).test(text(el))):
      financial?(showHeader?[header,financial]:[financial]):target?[target]:[];
    if(IL&&m.view==='top') {
      const title=dialog.querySelector('h2');
      if(!visible(title))return observedReply(false,'title-not-visible');
      targets.push(title);
      if(dialog.scrollHeight<=dialog.clientHeight+1) {
        targets.push(...[...dialog.querySelectorAll('h4')].filter(el=>/^(Status|CO Number|Registration Date|Annual Report Due Date|FEIN):/.test(text(el))));
        const latest=snapshotFinancialCell(dialog);if(latest)targets.push(latest);
      }
    }
    const inView=targets.every(el=>{const r=el.getBoundingClientRect();return r.top>=viewportTop&&r.bottom<=viewportBottom&&(!IL||(r.left>=0&&r.right<=innerWidth));});
    const sameDialog=snapshotDialog(m.query)===dialog;
    return observedReply(sameDialog&&inView,!sameDialog?'dialog-changed':!inView?'fields-outside-view':'ready');
  }
  let snapshotNvScroll=null;
  function snapshotNvEmptyContext(query) {
    if(!NV||query?.state!=='NV'||query.operation!=='search'||!nvLastSearch
        ||JSON.stringify(query)!==JSON.stringify(nvLastSearch)
        ||!location.hash.includes('screen=external-GenericFilingsSearch&tabRoute=business'))return null;
    try {
      const input=document.querySelector('input[id$="-entityName"]');
      if(!input||input.value!==query.name||!nvSearchModeSelected(nvLastSearchMode)
          ||document.querySelector('input[id$="-entityNumber"]')?.value!==''
          ||document.querySelector('input[id$="-nvBusinessId"]')?.value!=='')return null;
      const page=nvPage('Search Results',nvSearchHeaders);
      if(page.total!==0||page.rows.length)return null;
      const label=document.getElementById(input.getAttribute('aria-labelledby'));
      const heading=[...page.table.querySelectorAll('h4')].find(el=>text(el)==='Search Results');
      const empty=page.table.querySelector('.k-grid-norecords td');
      if(!label||!heading||!empty||!/^No records available$/i.test(text(empty)))return null;
      // Measure the original text node, not its tall empty-grid cell. No DOM
      // changes: the screenshot still contains the actual state-rendered text.
      const message=document.createRange();message.selectNodeContents(empty);
      const panels=[...document.querySelectorAll('section.app-l-body')].filter(visible);
      if(panels.length!==1)return null;
      const panel=panels[0],r=panel.getBoundingClientRect(),footer=document.querySelector('footer');
      const top=Math.max(0,r.top),bottom=Math.min(innerHeight,r.bottom,visible(footer)?footer.getBoundingClientRect().top:innerHeight);
      if(bottom-top<60)return null;
      return {panel,pairs:[[label,input],[heading],[message]],top,bottom,empty:true};
    }catch{return null;}
  }
  function snapshotNvContext(query) {
    if(query?.operation==='search')return snapshotNvEmptyContext(query);
    if(!NV||query?.state!=='NV'||query.operation!=='detail')return null;
    try {
      const business=nvFields(query.identifier),fields=business||nvReservationFields(query.identifier);
      if(!fields)return null;
      const title=business?'Entity Information':'Name Reservation Information';
      const forms=[...document.querySelectorAll('[role="form"]')].filter(el=>[...el.querySelectorAll('h4')].some(h=>text(h)===title));
      const panels=[...document.querySelectorAll('section.app-l-body')].filter(visible);
      if(forms.length!==1||panels.length!==1)return null;
      const wanted=business?['Entity Name','NV Business ID','Entity Status','Entity Type','FEIN','Solicits Charitable Contribution?','Annual Renewal Due Date/Expiration Date',...(/^E\d{7,14}-\d$/.test(query.identifier)?['Entity Number']:[])]:
        ['Reserved Name','Entity Number','Status','Formation Date','Expiration Date'];
      const pairs=[];
      for(const el of forms[0].querySelectorAll('h4,p')) {
        if(el.tagName==='H4'&&text(el)==='Agent Information')break;
        const label=el.querySelector('strong');
        if(label&&wanted.includes(text(label)))pairs.push([el,el.nextElementSibling]);
      }
      if(pairs.length!==wanted.length||pairs.some(pair=>pair.some(el=>!visible(el))))return null;
      const panel=panels[0],r=panel.getBoundingClientRect(),footer=document.querySelector('footer');
      const top=Math.max(0,r.top),bottom=Math.min(innerHeight,r.bottom,visible(footer)?footer.getBoundingClientRect().top:innerHeight);
      if(bottom-top<60)return null;
      // Keep every original entity-field pair, including the section title.
      // The required identity/status/date fields above remain the admission gate.
      // Do not skip intervening source fields just because matching did not use them.
      const complete=[];
      for(const el of forms[0].querySelectorAll('h4,p')) {
        if(el.tagName==='H4'&&text(el)==='Agent Information')break;
        if(el.tagName==='H4'&&text(el)===title)complete.push([el]);
        else if(el.querySelector('strong')&&el.nextElementSibling?.tagName==='P')complete.push([el,el.nextElementSibling]);
      }
      if(complete.length<pairs.length||complete.some(pair=>pair.some(el=>!visible(el))))return null;
      return {panel,pairs:complete,top,bottom};
    }catch{return null;}
  }
  function snapshotNvPlan(context) {
    if(!context)return null;
    const rows=context.pairs.map(elements=>({elements,top:Math.min(...elements.map(e=>e.getBoundingClientRect().top)),bottom:Math.max(...elements.map(e=>e.getBoundingClientRect().bottom))})).sort((a,b)=>a.top-b.top);
    const groups=[],height=context.bottom-context.top-4;
    for(const row of rows){
      if(row.bottom-row.top>height||row.elements.some(el=>{const r=el.getBoundingClientRect();return r.left<0||r.right>innerWidth;}))return null;
      let group=groups.at(-1);
      if(!group||Math.max(group.bottom,row.bottom)-group.top>height){group={top:row.top,bottom:row.bottom,elements:[]};groups.push(group);}
      group.bottom=Math.max(group.bottom,row.bottom);group.elements.push(...row.elements);
    }
    return groups.length<=(context.empty?3:8)?groups:null;
  }
  function snapshotNvBinding(query) {
    if(!NV||query?.state!=='NV'||query.operation!=='detail')return '';
    if(/verify you are human|user validation required|just a moment|access denied/i.test(document.body?.innerText||''))return '';
    const fields=nvFields(query.identifier)||nvReservationFields(query.identifier);
    return fields?JSON.stringify({identifier:query.identifier,fields:Object.entries(fields).sort((a,b)=>a[0].localeCompare(b[0]))}):'';
  }
  async function snapshotNvView(m) {
    if(m.worker_step!==undefined&&(!['prepare','observe'].includes(m.worker_step)||m.query?.operation!=='detail'))return {ok:false};
    const context=snapshotNvContext(m.query);
    const recordBinding=m.query?.operation==='detail'?snapshotNvBinding(m.query):'';
    if(!context||typeof m.command_id!=='string'||!m.command_id||m.command_id.length>200
      ||m.query?.operation==='detail'&&(!recordBinding||(m.source_binding!==undefined&&m.source_binding!==recordBinding)))return {ok:false};
    if(m.view!=='nv-0'&&m.query?.operation==='detail'&&snapshotNvScroll?.recordBinding!==recordBinding)return {ok:false};
    if(m.view==='restore'){
      if(snapshotNvScroll?.panel!==context.panel||snapshotNvScroll.command!==m.command_id||snapshotNvScroll.binding!==JSON.stringify(m.query))return {ok:false};
      context.panel.scrollTop=snapshotNvScroll.top;snapshotNvScroll=null;
      return {ok:true,...(m.returnMetadata===true&&m.query?.operation==='detail'
        ?{snapshot_metadata:snapshotMetadata(m.query)}:{})};
    }
    const groups=snapshotNvPlan(context),index=/^nv-[0-7]$/.test(m.view)?Number(m.view.slice(3)):-1;
    if(!groups||index<0||!groups[index])return {ok:false};
    if(index===0&&m.worker_step!=='observe')snapshotNvScroll={panel:context.panel,command:m.command_id,binding:JSON.stringify(m.query),recordBinding,top:context.panel.scrollTop};
    if(snapshotNvScroll?.panel!==context.panel||snapshotNvScroll.command!==m.command_id||snapshotNvScroll.binding!==JSON.stringify(m.query))return {ok:false};
    const group=groups[index];
    // Keep the original view when the complete selected record already fits.
    // Scrolling is only needed when a required original field is outside it.
    const inView=group.elements.every(el=>{const r=el.getBoundingClientRect();return r.top>=context.top&&r.bottom<=context.bottom&&r.left>=0&&r.right<=innerWidth;});
    const workerView=m.query?.operation==='detail'&&['prepare','observe'].includes(m.worker_step);
    if(!inView&&(!workerView||m.worker_step==='prepare'))context.panel.scrollTop+=group.top-context.top-2;
    // A background source timer is not a reliable paint observer. The worker
    // samples the same original fields and geometry within the existing cap.
    if(!workerView)await wfcAwait("content:snapshotNvView:2228:4",()=>(new Promise(resolve=>setTimeout(resolve,40))));
    const current=snapshotNvContext(m.query);
    const full=!!current&&(!NV||m.query?.operation!=='detail'||!snapshotNvPaintedLoader())&&current.panel===context.panel&&group.elements.every(el=>{const r=el.getBoundingClientRect();return visible(el)&&r.top>=current.top&&r.bottom<=current.bottom&&r.left>=0&&r.right<=innerWidth;});
    if(workerView)return {ok:true,view_protocol:'worker-settle-1',view_ready:full,
      view_text:group.elements.map(el=>text(el)),
      view_shape:current?[current.top,current.bottom,innerWidth,innerHeight,
        ...group.elements.flatMap(el=>{const r=el.getBoundingClientRect();return [r.top,r.bottom,r.left,r.right];})]
        .map(n=>Math.round(n*10)/10):null};
    return {ok:full};
  }
  function snapshotNvVisibility(query) {
    if(!NV||query?.state!=='NV'||!['detail','search'].includes(query.operation))return null;
    const context=snapshotNvContext(query),plan=snapshotNvPlan(context);
    return {source_detail:!!context&&!context.empty,source_search_empty:!!context?.empty,source_fields_visible:!!context&&context.pairs.flat().every(el=>{const r=el.getBoundingClientRect();return r.top>=context.top&&r.bottom<=context.bottom;}),capture_views:plan?plan.map((_,i)=>'nv-'+i):[],
      ...(query.operation==='detail'?{source_view_shape:context?[context.top,context.bottom,innerWidth,innerHeight,...context.pairs.flat().flatMap(el=>{const r=el.getBoundingClientRect();return [r.top,r.bottom,r.left,r.right];})].map(n=>Math.round(n*10)/10):null}:{})};
  }
  function snapshotNvPaintedLoader() {
    if(!NV)return false;
    if(typeof getComputedStyle!=='function'||!(innerWidth>0&&innerHeight>0))return true;
    const painted=el=>{
      if(!el||!el.getClientRects().length)return false;
      const own=getComputedStyle(el);
      if(own.visibility==='hidden'||own.visibility==='collapse')return false;
      for(let node=el;node;node=node.parentElement) {
        const style=getComputedStyle(node);
        if(style.display==='none'||Number(style.opacity)===0)return false;
      }
      const r=el.getBoundingClientRect();
      return r.width>0&&r.height>0&&r.right>0&&r.bottom>0&&r.left<innerWidth&&r.top<innerHeight;
    };
    return [...document.querySelectorAll('.app-loader-pane')].some(pane=>{
      const style=getComputedStyle(pane),color=style.backgroundColor;
      const background=!!color&&color!=='transparent'&&!/^rgba\(.*?,\s*0(?:\.0*)?\s*\)$/.test(color);
      return painted(pane)&&(background||style.backgroundImage&&style.backgroundImage!=='none')
        ||[...pane.querySelectorAll('.circle-loader')].some(painted);
    });
  }
  async function snapshotNvAfterVisualReady(query,commandId,sourceDeadline,captureDeadline) {
    const started=Date.now();
    // Registry identity/status may already be usable behind ORION's loader.
    // Optional pixels wait for its natural removal, preserving the original
    // absolute state/source deadlines and six seconds for capture/completion.
    const end=Math.min(sourceDeadline,Number.isFinite(captureDeadline)?captureDeadline:started)-6000;
    if(snapshotNvPaintedLoader()&&end>Date.now()) {
      try {await wfcAwait("content:snapshotNvAfterVisualReady:2267:11",()=>(wait(()=>!snapshotNvPaintedLoader(),Math.max(1,end-Date.now()))));} catch {}
    }
    const metadata=snapshotMetadata(query);
    return {command_id:commandId,query:JSON.parse(JSON.stringify(query)),observed_at:Date.now(),document_id:documentId,metadata,
      paint_readiness:{wait_ms:Math.max(0,Date.now()-started),clear:metadata.source_loading_visible===false}};
  }
  function snapshotAlGridLayout(query) {
    if(!AL||query?.state!=='AL'||query.operation!=='search')return null;
    const tables=[...document.querySelectorAll('table')].filter(t=>visible(t)
      &&[...t.querySelectorAll('thead tr:first-child th')].map(text).join('|')==='Name|License/Registration#|Status|Registration Type|Issued Date|Expiration Date|Address|City|State|Zip|Print');
    if(tables.length!==1)return null;
    const table=tables[0],box=table.parentElement;
    if(!box||box.id!=='tbl_div'||!(innerWidth>0&&box.clientWidth>0))return null;
    const r=table.getBoundingClientRect(),b=box.getBoundingClientRect();
    const clipped=r.left<b.left-1||r.right>b.right+1||r.left<0||r.right>innerWidth;
    const requested=Math.ceil(innerWidth*Math.max(1,(table.scrollWidth+24)/box.clientWidth)+32);
    return {source_viewport_width:innerWidth,source_grid_clipped:clipped,source_grid_viewport_width:Math.max(1024,Math.min(1600,requested))};
  }
  function snapshotNmPageFit(query) {
    if(!NM||query?.state!=='NM'||query.operation!=='detail')return null;
    const heading=document.querySelector('#MainContent_FormViewCharityDetail_LabelCharityName');
    const table=document.querySelector('#MainContent_GridViewStatuses');
    const match=text(heading).match(/^(.*?)\s*\((\d{2}-\d{7})\)$/);
    if(!match||match[2].replace('-','')!==query.identifier||match[1].trim()!==query.name
      ||location.pathname!=='/CharitySearch/CharityDetail.aspx'||(new URL(location.href).searchParams.get('FEIN')||'').replace('-','')!==query.identifier
      ||scrollX!==0||scrollY!==0||!table||table.rows.length<2
      ||[...table.rows[0].cells].map(text).join('|')!=='Tax Year|Registration Details|Status Date')return {source_page_fits:false};
    const rect=table.getBoundingClientRect(),nameRect=heading.getBoundingClientRect();
    const financials=document.querySelector('#Div2');
    if(rect.height<=0||nameRect.height<=0||nameRect.bottom>rect.top
      ||getComputedStyle(table).visibility==='hidden'||getComputedStyle(heading).visibility==='hidden'
      ||(financials&&financials.getBoundingClientRect().top<rect.bottom-1))return {source_page_fits:false};
    // Capture the untouched original page through its complete Status History.
    // Financials and Documents below this source boundary are outside the image.
    const bottom=Math.ceil(rect.bottom),elements=[...document.body.querySelectorAll('*')];
    if(elements.length>5000||bottom<200)return {source_page_fits:false};
    let fits=bottom<=innerHeight;
    for(const el of elements) {
      const r=el.getBoundingClientRect();
      if(r.width<=0||r.height<=0||r.top>=rect.bottom||r.bottom>rect.bottom+1)continue;
      const style=getComputedStyle(el);
      if(style.visibility==='hidden'||style.display==='none')continue;
      if(r.left<0||r.top<0||r.right>innerWidth||r.bottom>innerHeight)fits=false;
    }
    return {source_page_fits:fits,source_record_bottom:bottom,
      source_page_extent:[innerWidth,bottom]};
  }
  function snapshotMsSource(query) {
    if(!MS||query?.state!=='MS'||query.operation!=='detail')return null;
    const panel=document.querySelector('#printDiv1'),modal=document.querySelector('#modalwindow');
    if(!panel||!modal||!visible(panel)||!visible(modal))return null;
    const heading=panel.querySelector('font');
    const required=['Filing Number','Filing Status','Initial Date Filed','Expiration Date'];
    const rows=new Map();
    for(const tr of panel.querySelectorAll('tr')) {
      const label=tr.querySelector('td.infoText');
      if(!label||tr.cells.length<2)continue;
      const key=text(label).replace(/:$/,'');
      if(required.includes(key)) {
        if(rows.has(key))return null;
        rows.set(key,[label,tr.cells[1]]);
      }
    }
    if(rows.size!==required.length||text(rows.get('Filing Number')[1])!==query.identifier
        ||!text(rows.get('Filing Status')[1])||!text(heading))return null;
    const fields=required.flatMap(key=>rows.get(key));
    const binding=JSON.stringify([text(heading),...fields.map(text)]);
    const requiredBottom=Math.max(...fields.map(el=>el.getBoundingClientRect().bottom));
    const views=requiredBottom-heading.getBoundingClientRect().top>modal.clientHeight
      ?['top','filing']:['top'];
    return {modal,heading,fields,views,binding};
  }
  function snapshotMsFits(modal,el) {
    if(!snapshotSummaryPainted(el))return false;
    const clip=modal.getBoundingClientRect(),range=document.createRange();
    range.selectNodeContents(el);
    const rectangles=[...range.getClientRects()].filter(r=>r.width>0&&r.height>0);
    if(!rectangles.length)return !text(el);
    return rectangles.every(r=>r.top>=Math.max(0,clip.top)&&r.bottom<=Math.min(innerHeight,clip.bottom)
      &&r.left>=Math.max(0,clip.left)&&r.right<=Math.min(innerWidth,clip.right));
  }
  function snapshotMsDetail(query) {
    if(!MS||query?.state!=='MS'||query.operation!=='detail')return null;
    const source=snapshotMsSource(query);
    if(!source)return {source_ms_detail_ready:false};
    const targets=[source.heading,...source.fields];
    return {source_ms_detail_ready:true,source_ms_summary_visible:targets.every(el=>snapshotMsFits(source.modal,el)),
      source_ms_views:source.views,source_ms_binding:source.binding,document_id:documentId,
      source_ms_document_url:msFilingResource(query.identifier)};
  }
  function msFilingResource(identifier) {
    if(typeof msDocumentRequest==='undefined'||msDocumentRequest?.identifier!==identifier)return null;
    const matches=performance.getEntriesByType('resource').filter(entry=>
      entry.initiatorType==='xmlhttprequest'&&entry.startTime>=msDocumentRequest.start
      &&entry.name.startsWith(location.origin+'/online/portal/ch/page/charities-search/~/ViewXSLTFileByName.aspx?providerName=CH_EntityBasedFilingDetails&FilingId='));
    const urls=new Set(matches.map(entry=>entry.name));
    return urls.size===1?matches[0].name:null;
  }
  let snapshotMsScroll=null;
  function snapshotMsView(m) {
    const source=snapshotMsSource(m.query);
    if(!source||typeof m.command_id!=='string'||!m.command_id||m.command_id.length>200)return {ok:false};
    const {modal,heading,fields,views,binding}=source;
    const matches=()=>snapshotMsScroll?.modal===modal&&snapshotMsScroll.command===m.command_id
      &&snapshotMsScroll.binding===binding;
    if(m.view==='restore') {
      if(!matches())return {ok:false};
      modal.scrollTop=snapshotMsScroll.originalTop;
      snapshotMsScroll=null;
      return {ok:true};
    }
    if(!views.includes(m.view)||!['prepare','observe'].includes(m.worker_step))return {ok:false};
    const targets=views.length===1?[heading,...fields]:m.view==='top'?[heading]:fields;
    if(m.worker_step==='prepare') {
      if(m.view==='top'&&!matches())snapshotMsScroll={modal,command:m.command_id,binding,originalTop:modal.scrollTop};
      if(!matches())return {ok:false};
      const top=Math.min(...targets.map(el=>el.getBoundingClientRect().top));
      const bottom=Math.max(...targets.map(el=>el.getBoundingClientRect().bottom));
      const clip=modal.getBoundingClientRect();
      // Scroll the smallest distance that exposes this view, keeping all fields inside.
      const delta=top<clip.top ? top-clip.top : Math.max(0,bottom-clip.bottom);
      modal.scrollTop+=delta>0?Math.ceil(delta):Math.floor(delta);
      snapshotMsScroll.view=m.view;
    }
    if(!matches()||snapshotMsScroll.view!==m.view)return {ok:false};
    const shape=[modal.scrollTop,...targets.flatMap(el=>{
      const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round);
    })];
    return {ok:true,view_ready:targets.every(el=>snapshotMsFits(modal,el)),view_shape:shape,
      view_text:targets.map(text).join('\n'),view_protocol:'worker-settle-1'};
  }
  function snapshotNcDetail(query) {
    if(!NC||query?.state!=='NC'||query.operation!=='detail')return null;
    // Reuse the existing complete selected-profile parser; no source action.
    // A missing/changed identity or required field cannot become an image.
    try {
      const profile=ncProfile(query);
      return {document_id:documentId,source_viewport_width:innerWidth,
        source_detail:profile.ok===true,source_binding:JSON.stringify(profile.evidence.fields),
        source_page_fits:document.documentElement.scrollWidth<=innerWidth+1
          &&document.documentElement.scrollHeight<=innerHeight+1};
    } catch {
      return {document_id:documentId,source_viewport_width:innerWidth,source_detail:false};
    }
  }
  function snapshotGaPrimary(query) {
    if(!GA||query?.state!=='GA'||!Object.hasOwn(query,'identifier'))return null;
    const reject={source_ga_primary_ready:false};
    if(location.pathname!=='/verification/Details.aspx'||scrollX!==0||scrollY!==0)return reject;
    const boundary=document.querySelector('#more_details');
    if(!boundary)return reject;
    const spans=[...document.querySelectorAll('span[id]')].filter(el=>
      /^_ctl\d+__ctl\d+_(full_name|license_no|profession|license_type|status|issue_date|expiry|last_ren)$/.test(el.id)
      &&!!(el.compareDocumentPosition(boundary)&Node.DOCUMENT_POSITION_FOLLOWING));
    const fields={},elements=[];
    for(const el of spans){const key=el.id.match(/_(full_name|license_no|profession|license_type|status|issue_date|expiry|last_ren)$/)[1];
      if(Object.hasOwn(fields,key))return reject;fields[key]=text(el);elements.push(el);}
    if(!fields.full_name||fields.profession!=='Charities'||!fields.license_type||!fields.status
      ||(query.identifier?fields.license_no!==query.identifier:!query.record_name||fields.full_name!==query.record_name)
      ||query.record_name&&fields.full_name!==query.record_name)return reject;
    const bottom=Math.ceil(boundary.getBoundingClientRect().top);
    if(!Number.isInteger(bottom)||bottom<200||bottom>3000)return reject;
    let fits=bottom<=innerHeight;
    for(const el of elements){if(!text(el))continue;const r=el.getBoundingClientRect(),style=getComputedStyle(el);
      if(r.height<=0||r.width<=0||r.top<0||r.bottom>bottom||style.visibility==='hidden'||style.display==='none')return reject;
      const range=document.createRange();range.selectNodeContents(el);const t=range.getBoundingClientRect();
      if(t.left<0||t.right>innerWidth||t.bottom>innerHeight)fits=false;}
    return {source_ga_primary_ready:true,source_ga_primary_fits:fits,source_ga_primary_bottom:bottom,
      source_binding:JSON.stringify(fields),document_id:documentId,source_viewport_width:innerWidth};
  }
  function snapshotMetadata(query) {
    const dialog=snapshotDialog(query);
    const capture_views=dialog?snapshotSummaryPlan(dialog):null;
    return {...(snapshotGaPrimary(query)||{}),...(snapshotNcDetail(query)||{}),...(NM&&query?.state==='NM'&&query.operation==='detail'?{source_viewport_width:innerWidth}:{}),...(snapshotMsDetail(query)||{}),...(snapshotNmPageFit(query)||{}),...(snapshotAlGridLayout(query)||{}),url:location.href,public_text:((IL||TN)&&dialog?dialog.innerText:document.body?.innerText||'').slice(0,20000),
      ...(dialog?{source_summary_ready:!!snapshotSummaryFields(dialog)}:{}),
      ...(IL&&dialog?{source_heading_texts:[...dialog.querySelectorAll('h4')].slice(0,40).map(el=>text(el).slice(0,500))}:{}),
      ...(TN&&query?.operation==='detail'?{document_id:documentId}:{}),
      ...(NV?{document_id:documentId,...(query?.operation==='detail'?{source_binding:snapshotNvBinding(query)}:{})}:{}),
      ...((TN&&query?.operation==='detail'||IL&&query?.state==='IL'&&Object.hasOwn(query,'identifier'))?{source_detail:!!dialog}:{}),...(snapshotNvVisibility(query)||{}),...(NV?{source_visible:document.visibilityState==='visible',...(query?.operation==='detail'?{source_loading_visible:snapshotNvPaintedLoader()}:{})}:{}),...(capture_views?{capture_views}:{})};
  }
// Per-document passive message timing; no DOM changes, polling or extra requests.
const wfcActive=new Map();let wfcSequence=0;
function ilObserveReadiness(outcome, formWaitMs) {
  // Read public DOM readiness only. No verification values, queries, cookies,
  // input values, URLs with paths, or page-script internals are retained.
  if (!IL || !wfcActive.size) return;
  try {
    const buttons=[...document.querySelectorAll('button')].filter(el=>text(el)==='Search');
    const controls=buttons.slice(0,4).map(el=>{
      const rect=el.getBoundingClientRect?.();
      const style=typeof getComputedStyle==='function'?getComputedStyle(el):null;
      return {visible:visible(el),disabled:!!el.disabled,
        width:rect?Math.round(rect.width):null,height:rect?Math.round(rect.height):null,
        display:style?.display||null,visibility:style?.visibility||null,
        hidden_ancestors:(()=>{let count=0,node=el.parentElement;
          for(let n=0;node&&n<8;n++,node=node.parentElement) {
            const s=typeof getComputedStyle==='function'?getComputedStyle(node):null;
            if(node.hidden||s?.display==='none'||s?.visibility==='hidden')count++;
          }return count;})()};
    });
    const resources=[];
    try {
      for(const entry of performance.getEntriesByType('resource').slice(-30)) {
        const host=new URL(entry.name).hostname;
        if(!host)continue;
        resources.push({host,initiator:entry.initiatorType||'unknown',
          duration_ms:Math.round(entry.duration||0),
          response_status:Number.isFinite(entry.responseStatus)?entry.responseStatus:null});
      }
    } catch { /* Optional timing API may be absent. */ }
    const data={form_wait_ms:formWaitMs,document_ready_state:document.readyState||'unknown',
      page_visibility:document.visibilityState||'unknown',search_button_count:buttons.length,
      controls,verification_container_present:!!document.querySelector('div[id^="recaptcha_"]'),
      recent_public_resources:resources,resource_status_zero_is_not_failure_proof:true};
    for(const trace of wfcActive.values())wfcEvent(trace,'illinois.form-readiness',outcome,
      {...data,attribution_ambiguous:wfcActive.size>1});
  } catch { /* Observation must never change readiness or the search result. */ }
}
// One bounded, passive sample per owned search document. Use the same
// performance clock as ResourceTiming to line up renderer work with delays.
let rendererWindow;
function observeRendererWindow(action) {
  if (rendererWindow || !(TN || IL || NV || MS || NC || GA) || action !== 'registry-ready') return;
  rendererWindow = {start:performance.now(), count:0, total:0, longest:0, supported:false};
  if (!globalThis.PerformanceObserver?.supportedEntryTypes?.includes('longtask')) return;
  const sample = rendererWindow;
  const accept = entries => {
    for (const entry of entries) {
      if (entry.startTime < sample.start || entry.startTime >= sample.start + 120000) continue;
      sample.count++;
      sample.total += entry.duration;
      if (entry.duration > sample.longest) {
        sample.longest = entry.duration;
        sample.longestStart = entry.startTime;
      }
    }
  };
  const observer = new PerformanceObserver(list => accept(list.getEntries()));
  observer.observe({type:'longtask'});
  sample.supported = true;
  sample.drain = () => accept(observer.takeRecords());
  setTimeout(() => {sample.drain(); observer.disconnect();}, 120000);
}
function wfcBegin(action) {
  const trace={id:++wfcSequence,action,received_epoch_seconds:Date.now()/1000,
    document_id:documentId,visibility_at_receive:document.visibilityState,
    overlapping_messages:[...wfcActive.keys()],events:[],failures:[],dropped_events:0};
  try {
    observeRendererWindow(action);
    const entry=performance.getEntriesByType('navigation')[0];
    if(entry)trace.navigation=wfcTiming(entry);
  } catch {trace.navigation_unavailable=true;}
  wfcActive.set(trace.id,trace);return trace;
}
function wfcEvent(trace,stage,outcome,fields={}) {
  const event={stage,outcome,at_seconds:Date.now()/1000-trace.received_epoch_seconds,...fields};
  if(trace.events.length<400)trace.events.push(event);
  else trace.dropped_events++;
  if(outcome==='exception'){if(trace.failures.length>=40)trace.failures.shift();trace.failures.push(event);}
}
function wfcAwait(stage,operation) {
  const traces=[...wfcActive.values()],start=Date.now();
  for(const t of traces)wfcEvent(t,stage,'started',{attribution_ambiguous:traces.length>1});
  function end(outcome,error){for(const t of traces)wfcEvent(t,stage,outcome,{duration_seconds:(Date.now()-start)/1000,error_type:error?.name||null});}
  try{return Promise.resolve(operation()).then(value=>{end('returned');return value;},error=>{end('exception',error);throw error;});}
  catch(error){end('exception',error);throw error;}
}
function wfcReply(trace,reply,value) {
  try {
    const sample = rendererWindow;
    if (sample && ['registry-tn','registry-il','registry-nv','registry-ms','registry-nc','registry-ga'].includes(trace.action)) {
      sample.drain?.();
      wfcEvent(trace,'renderer.long-tasks','observed',{
        supported:sample.supported, window_start_epoch_ms:Math.round(performance.timeOrigin+sample.start),
        window_ms:Math.round(Math.min(120000,performance.now()-sample.start)),
        count:sample.count, total_ms:Math.round(sample.total), longest_ms:Math.round(sample.longest),
        longest_start_offset_ms:sample.count?Math.round(sample.longestStart-sample.start):null
      });
    }
  } catch { /* A missing timing observation must never affect the reply. */ }
  wfcActive.delete(trace.id);
  reply({...value,wf_content:{...trace,finished_epoch_seconds:Date.now()/1000,
    visibility_at_reply:document.visibilityState,active_messages_at_reply:[...wfcActive.keys()]}});
}
function wfcTiming(entry) {
  const result={type:entry.entryType,initiator:entry.initiatorType||'navigation'};
  for(const key of ['startTime','duration','domainLookupStart','domainLookupEnd','connectStart','connectEnd',
    'requestStart','responseStart','responseEnd','domInteractive','domContentLoadedEventEnd','loadEventEnd'])
    if(Number.isFinite(entry[key]))result[key+'_seconds']=entry[key]/1000;
  // Zero timing values may mean reuse OR unavailable cross-origin timing; do not label cache hits.
  result.zero_timing_is_not_cache_proof=true;
  return result;
}
try {
  if(typeof PerformanceObserver==='function')new PerformanceObserver(list=>{
    for(const entry of list.getEntries())for(const trace of wfcActive.values()) {
      const data=wfcTiming(entry);
      try{data.host=new URL(entry.name).hostname;}catch{}
      wfcEvent(trace,'source.resource','completed',data);
    }
  }).observe({type:'resource',buffered:false});
} catch { /* Passive performance data may be unavailable. */ }

  chrome.runtime.onMessage.addListener((m,sender,originalReply)=>{
    if(sender.id!==chrome.runtime.id || !m?.action?.startsWith('registry-')) return false;
    const contentTrace=wfcBegin(m.action),reply=value=>wfcReply(contentTrace,originalReply,value);
    if(TN && m.action==='registry-tn-grid-progress') {
      reply({loading:tnGridLoadingFor(m.gridCommand)});return false;
    }
    if(m.action==='registry-snapshot-metadata') {
      if(m.settle===true&&(TN||NV||IL)) {
        // Nevada's original panel has a 0.2s height transition after resize.
        setTimeout(()=>reply(snapshotMetadata(m.query)),40);return true;
      }
      reply(snapshotMetadata(m.query));return false;
    }
    if(m.action==='registry-snapshot-view') {
      snapshotView(m).then(reply,()=>reply({ok:false}));return true;
    }
    handle(m).then(reply,error=>{
      const code=error?.message||'';
      if(GA)wfcEvent(contentTrace,'ga-command-rejected','exception',{
        error_type:error?.name||'Error',
        reason:/^(?:REGISTRY|NY_CONNECTOR)_[A-Z_]+$/.test(code)?code:'UNEXPECTED_ERROR',
        ...(m.action==='registry-ga-detail'&&error.ga_detail?{detail:error.ga_detail}:{})});
      if (NV) nvTrace('command-failed',{code:/^REGISTRY_[A-Z_]+$/.test(code)?code:'UNEXPECTED_ERROR'});
      const msSearchError=MS&&m.action==='registry-ms'&&m.query?.operation==='search'
        && ['NY_CONNECTOR_MS_SEARCH_UNAVAILABLE','NY_CONNECTOR_MS_SEARCH_REJECTED',
            'NY_CONNECTOR_MS_SEARCH_DENIED','NY_CONNECTOR_MS_SEARCH_INTERRUPTED','NY_CONNECTOR_MS_SEARCH_COOLDOWN'].includes(code);
      const trialReason=msSearchError ? code : (NC||NV||TN) && /^REGISTRY_(?:(?:NC|NV|TN)_[A-Z_]+|WRONG_ORIGIN|COMMAND_INVALID|RESPONSE_INCOMPLETE)$/.test(code)
        ? 'NY_CONNECTOR_'+code : null;
      const ilReasons={REGISTRY_RESPONSE_INCOMPLETE:'NY_CONNECTOR_IL_RESPONSE_TIMEOUT',REGISTRY_RESULTS_INCOMPLETE:'NY_CONNECTOR_IL_RESULTS_INCOMPLETE',REGISTRY_TOTAL_CHANGED:'NY_CONNECTOR_IL_TOTAL_CHANGED',REGISTRY_RESULT_LIMIT:'NY_CONNECTOR_IL_RESULT_LIMIT',REGISTRY_PAGINATION_INCOMPLETE:'NY_CONNECTOR_IL_PAGINATION_INCOMPLETE'};
      const msDetailUnavailable=MS&&m.action==='registry-ms'&&m.query?.operation==='detail'
        &&code==='REGISTRY_RESPONSE_INCOMPLETE'&&msLastDiagnostic?.detail?.click_dispatched
        &&msLastDiagnostic.detail.empty_dialog===true;
      reply({ok:false,reason:(msDetailUnavailable?'NY_CONNECTOR_MS_DETAIL_UNAVAILABLE':trialReason) || (AL && code==='NY_CONNECTOR_AL_VERIFICATION_REQUIRED' ? code : TN && code==='NY_CONNECTOR_TN_VERIFICATION_OR_FORM_PENDING' ? code : /^NY_CONNECTOR_IL_(?:VERIFICATION_PENDING|FORM_READY_TIMEOUT|FORM_DISABLED|FORM_MISSING|DETAIL_(?:NOT_OPENED|NOT_CLOSED|BLANK|IDENTITY_INCOMPLETE|RESPONSE_TIMEOUT))$/.test(code) ? code : IL && ilReasons[code] || 'NY_CONNECTOR_INCOMPLETE'),
        ...(NV ? {nv_readiness:{...nvReadiness(),page_visibility:document.visibilityState,
          ...(error.nvSearchDispatch ? {search_dispatch:error.nvSearchDispatch} : {}),
          ...(error.nvReturnDiagnostic ? {return_to_results:error.nvReturnDiagnostic} : {})}} : {}),
        ...(MS ? {ms_diagnostic:{...msLastDiagnostic,source_error:/^REGISTRY_[A-Z_]+$/.test(code)?code:'UNEXPECTED_ERROR'}} : {}),
        ...(NC && code==='REGISTRY_NC_CARD_CHANGED' && error.ncCardField ? {nc_card_field:error.ncCardField} : {}),
        ...(NC && m.action==='registry-nc-rows' && code==='REGISTRY_NC_RESULT_COUNT_MISMATCH' && error.ncPartialCandidates ? {nc_partial_candidates:error.ncPartialCandidates} : {}),
        ...(TN ? {tn_diagnostics:tnLastDiagnostics} : {}),
        ...(TN&&code==='REGISTRY_TN_RATE_LIMITED'&&Number.isSafeInteger(error.retryAfterMs)&&error.retryAfterMs>=0?{tn_retry_after_ms:error.retryAfterMs}:{}),
        ...(IL && error.diagnostics ? {diagnostics:error.diagnostics} : {})});
    });
    return true;
  });
})();
