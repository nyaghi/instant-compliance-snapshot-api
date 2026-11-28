/* Reviewed names are local to this run; evidence suggestions never start checks. */
(() => {
  "use strict";
  const panel = document.getElementById("organizationIdentity");
  if (!panel) return;
  const nameInput = document.getElementById("organizationName");
  const einInput = document.getElementById("ein");
  const find = document.getElementById("findAlternateNames");
  const add = document.getElementById("addAlternateName");
  const list = document.getElementById("alternateNameList");
  const message = document.getElementById("identityMessage");
  const review = document.getElementById("identityReview");
  const summary = document.getElementById("identitySummary");
  const elapsed = document.getElementById("identityElapsed");
  const addressList = document.getElementById("identityAddressList");
  let addresses = [], officeEvidence = "", affiliateLegalName = "", irsChapterScope = "", affiliateNameNeeded = false;
  let revision = 0, reviewedIdentity = "", rows = [], busy = false, controller;
  let discoveryStartedAt = 0, discoveryInterval;
  const identity = () => `${einInput.value.replace(/\D/g, "")}|${nameInput.value.trim()}`;
  const changed = () => window.dispatchEvent(new Event("cc-identity-change"));
  const text = (tag, value, cls) => { const node = document.createElement(tag); node.textContent = value; if (cls) node.className = cls; return node; };
  function discoveryTime() {
    const seconds = Math.max(0, Math.floor((performance.now() - discoveryStartedAt) / 1000));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }
  function startDiscoveryTimer() {
    clearInterval(discoveryInterval); discoveryStartedAt = performance.now();
    if (!elapsed) return;
    elapsed.hidden = false; elapsed.textContent = "Finding names… 0:00";
    discoveryInterval = setInterval(() => { elapsed.textContent = `Finding names… ${discoveryTime()}`; }, 1000);
  }
  function invalidate() {
    revision++; controller?.abort(); reviewedIdentity = ""; rows = []; addresses = []; affiliateLegalName = ""; irsChapterScope = ""; affiliateNameNeeded = false; officeEvidence = "";
    addressList?.replaceChildren();
    clearInterval(discoveryInterval);
    if (elapsed) { elapsed.hidden = true; elapsed.textContent = ""; }
    list.replaceChildren(); review.hidden = true; find.disabled = busy;
    find.textContent = "1. Find alternate names";
    message.textContent = "We’ll check EIN-linked state and IRS records. Review the names before running your checks.";
    changed();
  }
  [einInput, nameInput].forEach(input => input.addEventListener("input", invalidate));
  function render() {
    list.replaceChildren();
    if (addressList) {
      addressList.replaceChildren();
      if (addresses.length) addressList.append(text('p', 'EIN-verified organization addresses', 'font-semibold text-slate-900'));
      for (const address of addresses) {
        const item = text('div', '', 'mt-2 text-xs text-slate-600');
        item.append(text('p', [address.street, address.city, address.state, address.postal_code].filter(Boolean).join(', ')));
        if (address.historical) item.append(text('p', 'Historical address'));
        for (const evidence of address.evidence || []) {
          const proof = text('a', [evidence.source, evidence.source_date ? `source ${evidence.source_date.slice(0,10)}` : '', evidence.checked_date ? `checked ${evidence.checked_date}` : ''].filter(Boolean).join(' · '), 'mr-2 underline');
          if (/^https:\/\//.test(evidence.url || '')) { proof.href = evidence.url; proof.target = '_blank'; proof.rel = 'noopener noreferrer'; }
          item.append(proof);
        }
        addressList.append(item);
      }
    }
    rows.forEach((row, index) => {
      const box = text("div", "", "rounded-lg border border-slate-200 bg-white p-3");
      const line = text("div", "", "flex items-start gap-2");
      const check = document.createElement("input"); check.type = "checkbox"; check.checked = row.selected;
      check.className = "mt-3"; check.setAttribute("aria-label", `Use alternate name ${index + 1}`);
      check.addEventListener("change", () => { row.selected = check.checked; });
      const input = document.createElement("textarea"); input.rows = 2; input.value = row.name; input.maxLength = 300;
      input.className = "min-w-0 flex-1 rounded border border-slate-300 px-2 py-2 text-sm";
      input.setAttribute("aria-label", `Alternate name ${index + 1}`);
      const remove = text("button", "Remove", "py-2 text-xs underline text-slate-600"); remove.type = "button";
      remove.setAttribute("aria-label", `Remove alternate name ${index + 1}`);
      remove.addEventListener("click", () => { rows.splice(index, 1); render(); });
      const proof = text("p", "", "mt-2 text-xs leading-relaxed text-slate-600");
      const describe = () => {
        proof.replaceChildren();
        if (row.identity_conflict && row.name === row.original) {
          const conflict = row.identity_conflict;
          proof.append(text("span", `${conflict.explanation} ${conflict.candidate_name} · EIN ${conflict.candidate_ein} · ${conflict.candidate_location}. `));
          if (/^https:\/\//.test(conflict.source_url || "")) {
            const link = text("a", "Review source record", "underline"); link.href = conflict.source_url;
            link.target = "_blank"; link.rel = "noopener noreferrer"; proof.append(link);
          }
          return;
        }
        if (!row.verified || row.name !== row.original) {
          proof.textContent = "User-entered name — not independently verified."; return;
        }
        proof.append(text("span", row.historical ? "Historical name · EIN verified. " : "EIN verified. "));
        const seen = new Set();
        for (const evidence of row.evidence || []) {
          const key = `${evidence.source}|${evidence.type}`; if (seen.has(key)) continue; seen.add(key);
          const link = text("a", `${evidence.source}: ${evidence.type}`, "underline");
          if (/^https:\/\//.test(evidence.url || "")) { link.href = evidence.url; link.target = "_blank"; link.rel = "noopener noreferrer"; }
          const date = evidence.source_date ? ` · source ${evidence.source_date.slice(0, 10)}` : "";
          const retrieved = evidence.retrieved_at ? ` · checked ${evidence.retrieved_at.slice(0, 10)}` : "";
          proof.append(link, document.createTextNode(`${date}${retrieved}. `));
        }
      };
      input.addEventListener("input", () => { input.value = input.value.replace(/[\r\n\t]+/g, " "); row.name = input.value; describe(); }); describe();
      line.append(check, input, remove); box.append(line, proof); list.append(box);
    });
    add.disabled = busy || rows.length >= 32;
  }
  add.addEventListener("click", () => {
    if (rows.length >= 32 || busy) return;
    rows.push({name: "", original: "", selected: true, verified: false}); render();
    list.lastElementChild?.querySelector('textarea')?.focus();
  });
  find.addEventListener("click", async () => {
    if (busy) return;
    const config = window.CCIdentityConfig?.();
    if (!config) return;
    if (!nameInput.value.trim() || !/^\d{9}$/.test(einInput.value.replace(/\D/g, ""))) {
      message.textContent = "Enter the organization name and nine-digit EIN first."; nameInput.focus(); return;
    }
    if (!config.email || !config.admin_passcode) {
      message.textContent = "Enter your Compliance Express email and passcode below, then find alternate names.";
      document.getElementById("email")?.focus(); return;
    }
    const requestIdentity = identity(), requestRevision = ++revision;
    let discoveryCompleted = false;
    startDiscoveryTimer();
    reviewedIdentity = ""; affiliateLegalName = ""; irsChapterScope = ""; affiliateNameNeeded = false; officeEvidence = ""; find.disabled = true; find.textContent = "Finding alternate names…";
    nameInput.disabled = true; einInput.disabled = true;
    message.textContent = "Checking EIN-linked records in 14 states and the IRS…"; changed();
    controller = new AbortController(); const timeout = setTimeout(() => controller.abort(), 70000);
    const requestedName = nameInput.value.trim(), requestedEin = einInput.value.trim();
    try {
      const response = await fetch(`${config.apiBase}/api/discover-names`, {method: "POST", headers: {"Content-Type": "application/json"}, signal: controller.signal,
        body: JSON.stringify({organization_name: requestedName, ein: requestedEin, email: config.email, admin_passcode: config.admin_passcode})});
      const data = await response.json();
      clearTimeout(timeout);
      if (requestRevision !== revision || requestIdentity !== identity()) return;
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) { message.textContent = data.error || "Unlock staging to continue."; return; }
        if (data.code === "PERFORMANCE_LAB_EXPIRED") { message.textContent = data.error; return; }
        throw new Error(data.error || "Name discovery did not complete.");
      }
      data.names ||= [];
      // Discovery finishes with the master's EIN-linked state and IRS evidence.
      // Connector registration checks run only when the user starts compliance.

      if (requestRevision !== revision || requestIdentity !== identity()) return;
      rows = (data.names || []).slice(0, 7).map(row => ({...row, original: row.name, selected: !row.identity_conflict}));
      affiliateLegalName = typeof data.affiliate_legal_name === "string" ? data.affiliate_legal_name : "";
      affiliateNameNeeded = data.affiliate_name_needed === true;
      irsChapterScope = typeof data.irs_chapter_scope === "string" ? data.irs_chapter_scope : "";
      addresses = Array.isArray(data.addresses) ? data.addresses : [];
      officeEvidence = typeof data.ny_office_evidence === "string" && data.ny_office_evidence.length <= 16000 ? data.ny_office_evidence : "";
      const limitations = (data.sources || []).filter(source => !source.complete).map(source => `${source.source}: ${source.limitation || "Some records were unavailable."}`);
      message.textContent = limitations.length ? `Some sources were unavailable. You can review the names found, add names, and continue. ${limitations.join(" ")}` :
        rows.length ? "Review the names below. Keep only names that belong to this organization." : "No additional names were confirmed. You can add names or continue with your entered name.";
      if (data.names_omitted > 0 || data.names.length > 7) message.textContent += " Showing up to seven prioritized names. You can add another known name if needed.";
      reviewedIdentity = requestIdentity;
      discoveryCompleted = true;
    } catch (error) {
      if (requestRevision !== revision || requestIdentity !== identity()) return;
      rows = []; addresses = []; affiliateLegalName = ""; irsChapterScope = ""; affiliateNameNeeded = false; officeEvidence = ""; reviewedIdentity = requestIdentity;
      message.textContent = "Alternate-name discovery could not finish. You can enter names manually or continue with your entered name. Registration checks have not started.";
    } finally {
      clearTimeout(timeout);
      nameInput.disabled = busy; einInput.disabled = busy;
      if (requestRevision === revision) {
        clearInterval(discoveryInterval);
        if (elapsed) elapsed.textContent = discoveryCompleted ? `Name discovery completed in ${discoveryTime()}` : `Name discovery stopped after ${discoveryTime()}`;
        find.disabled = busy; find.textContent = "Find names again"; review.hidden = !reviewedIdentity;
        summary.textContent = `${nameInput.value.trim()} · EIN ${einInput.value.trim()}`;
        if (affiliateLegalName) summary.textContent += " · EIN-linked registration name: " + affiliateLegalName;
        if (affiliateNameNeeded) message.textContent = "The IRS identifies a separate chapter under this EIN. Enter its full registered name above and find names again to check this organization.";
        if (irsChapterScope) summary.textContent += " · IRS chapter used for matching: " + irsChapterScope;
        render(); changed();
      }
    }
  });
  window.CCIdentity = Object.freeze({
    ready: () => !affiliateNameNeeded && !!reviewedIdentity && reviewedIdentity === identity(),
    matchingName: () => {
      const entered = nameInput.value.trim();
      if (reviewedIdentity !== identity()) return entered;
      if (affiliateLegalName) return affiliateLegalName;
      return irsChapterScope ? entered + " - " + irsChapterScope : entered;
    },
    officeEvidence: () => reviewedIdentity && reviewedIdentity === identity() ? officeEvidence : "",
    names: () => rows.filter(row => row.selected && row.name.trim()).map(row => row.name.trim()),
    setBusy(value) {
      busy = value; find.disabled = value; nameInput.disabled = value; einInput.disabled = value;
      panel.querySelectorAll("input, textarea, button").forEach(element => { element.disabled = value; });
      if (!value) add.disabled = rows.length >= 32;
    },
    focus: () => { panel.scrollIntoView({block: "center", behavior: "smooth"}); find.focus(); }
  });
})();
