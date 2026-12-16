/* Environment-bound UI integration. Credentials stay between this page and its API. */
(() => {
  "use strict";
  const ORIGIN = location.origin;
  // The release builder sets fixed origins and the matching backend together.
  const APP_ORIGINS = ["https://staging.compliance-express.com"];
  const API = "https://instant-compliance-snapshot-api-staging-8dnk.onrender.com";
  if (!APP_ORIGINS.includes(ORIGIN)) return;
  const waiting = new Map();
  window.addEventListener("message", event => {
    const m = event.data;
    if (event.source !== window || event.origin !== ORIGIN || m?.channel !== "cc-ny-staging-v1" || m.direction !== "response") return;
    const task = waiting.get(m.id); if (!task) return;
    if (m.progress) { task.onProgress?.(m); return; }
    waiting.delete(m.id); clearTimeout(task.timer); task.resolve(m);
  });
  const compatible = response => response?.ok && ["lookup-tab-v1", "verification-retry-v1", "search-verification-retry-v1", "search-schema-errors-v1", "nullable-ein-v1", "queue-v1", "connection-recovery-v1", "recovery-causes-v1", "cleanup-ack-v1", "timeout-recovery-v1", "resume-v1", "verified-detail-v1", "detail-navigation-v1"].every(capability => response.capabilities?.includes(capability));
  let refreshing = null, activeLookups = 0;
  const recoveryMessage = (reason, retryAt) => ({
    NY_CONNECTOR_RECOVERY_PAGE_OPEN: "Close your other New York registry page before refreshing this connection. Your CharityClarity Aurora results are saved on this page.",
    NY_CONNECTOR_RECOVERY_COOLDOWN: "A connection refresh was already attempted recently. New York checks can be tried again after the recovery pause.",
    NY_CONNECTOR_RECOVERY_REJECTED: "New York still rejected verification after the connection refresh. Your other state results are unchanged.",
    NY_CONNECTOR_RECOVERY_FAILED: "The New York connection refresh could not finish. Your other state results are unchanged.",
    NY_CONNECTOR_TIMEOUT: "New York verification did not finish within the time allowed. Your other state results are unchanged.",
    NY_CONNECTOR_VERIFY_RESPONSE_TIMEOUT: "New York verification did not finish within the time allowed. Your other state results are unchanged.",
    NY_CONNECTOR_TAB_READY_TIMEOUT: "The New York registry page did not finish loading in time. Your other state results are unchanged.",
    NY_CONNECTOR_VERIFICATION_NETWORK_ERROR: "The connection to New York was interrupted during verification. Your other state results are unchanged.",
    NY_CONNECTOR_VERIFICATION_REQUIRED: "New York did not confirm verification. Your other state results are unchanged.",
    NY_CONNECTOR_RATE_LIMITED: "New York is limiting requests. Your other state results are unchanged.",
    NY_CONNECTOR_INCOMPLETE: "New York returned an incomplete verification response. Your other state results are unchanged.",
    NY_CONNECTOR_INTERRUPTED: "The browser connection was interrupted. Retry the New York check when the connector is connected."
  }[reason] || "The New York connection could not be refreshed. Your other state results are unchanged.") +
    (Number.isFinite(retryAt) && retryAt > Date.now() ? ` You can refresh again at ${new Date(retryAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.` : "");
  function bridge(action, query, lookupId, onProgress, intent, signal, evidenceProtocol) {
    return new Promise((resolve, reject) => {
      signal?.throwIfAborted();
      const id = crypto.randomUUID().replaceAll("-", "");
      const abort = () => { waiting.delete(id); clearTimeout(timer); reject(signal.reason); };
      const complete = value => { signal?.removeEventListener('abort', abort); resolve(value); };
      // Allow a delayed readiness reply before declaring the connector unavailable.
      const duration = action === "ping" ? 5000 : action === "acquire" ? 1205000 : ["search", "refresh"].includes(action) ? 290000 : ["finish","capture_empty","capture_selected"].includes(action) ? 15000 : 1500;
      const timer = setTimeout(() => { waiting.delete(id); complete({ ok: false, reason: action === "ping" ? "NY_CONNECTOR_UNAVAILABLE" : action === "acquire" ? "NY_CONNECTOR_QUEUE_TIMEOUT" : "NY_CONNECTOR_TIMEOUT" }); }, duration);
      waiting.set(id, { resolve: complete, timer, onProgress });
      signal?.addEventListener('abort', abort, {once:true});
      window.postMessage({ channel: "cc-ny-staging-v1", direction: "request", id, action, ...(query ? { query } : {}), ...(lookupId ? { lookup_id: lookupId } : {}), ...(intent ? { intent } : {}), ...(action === "acquire" && ["al-final-empty-v1","al-selected-capture-v1"].includes(evidenceProtocol) ? {evidence_protocol:evidenceProtocol}: {}) }, ORIGIN);
    });
  }
  async function setup() {
    const box = document.getElementById("nyConnectorSetup");
    if (!box) return;
    const response = await bridge("ping");
    const ready = !!compatible(response) && response.capabilities?.includes("il-ga-public-dom-v1") && response.capabilities?.includes("ga-exempt-record-v1") && response.capabilities?.includes("ga-legacy-rows-v1") && response.capabilities?.includes("il-ga-complete-search-v2") && response.capabilities?.includes("il-session-reuse-v1") && response.capabilities?.includes("il-large-pages-v1") && response.capabilities?.includes("il-dom-events-v1"), update = !!response.ok && !ready;
    box.hidden = false;
    const message = box.querySelector("[data-connector-message]");
    message.textContent = ready ? "Registry connector connected. Keep Chrome open while checks run." : update ? "Your registry connector needs an update. Follow the three update steps, then refresh CharityClarity Aurora." : "Connect this browser to New York, Illinois and Georgia using the three setup steps.";
    const refreshButton = box.querySelector("[data-connector-refresh]");
    if (refreshButton) {
      refreshButton.hidden = !ready; refreshButton.disabled = !!refreshing || activeLookups > 0;
      if (!refreshButton.dataset.bound) {
        refreshButton.dataset.bound = "true";
        refreshButton.addEventListener("click", () => refresh().catch(() => {}));
      }
    }
    document.querySelectorAll("[data-connector-install]").forEach(element => { element.hidden = ready; });
    document.querySelectorAll("[data-connector-first-install]").forEach(element => { element.hidden = ready || update; });
    document.querySelectorAll("[data-connector-update]").forEach(element => { element.hidden = !update; });
    document.querySelectorAll("[data-connector-ready]").forEach(element => { element.hidden = !ready; });
    document.querySelectorAll("[data-connector-setup-link]").forEach(element => { element.textContent = update ? "Update the registry connector" : "Set up the registry connector"; });
    box.dataset.state = ready ? "ready" : update ? "update" : "missing";
  }
  function refresh() {
    if (refreshing) return refreshing;
    if (activeLookups) return Promise.resolve({ ok: false, reason: "NY_CONNECTOR_INVALID_SEQUENCE" });
    const box = document.getElementById("nyConnectorSetup");
    const note = box?.querySelector("[data-connector-recovery]");
    const button = box?.querySelector("[data-connector-refresh]");
    const progress = text => { if (note) { note.hidden = false; note.textContent = text; } };
    if (button) button.disabled = true;
    refreshing = (async () => {
      const lookupId = crypto.randomUUID().replaceAll("-", "");
      let verified = false;
      try {
        const connected = await bridge("ping");
        if (!compatible(connected)) { await setup(); return { ok: false, reason: "NY_CONNECTOR_UPDATE_REQUIRED" }; }
        progress("Waiting to refresh the New York connection…");
        const admitted = await bridge("acquire", null, lookupId, () => progress("Waiting for the current New York check to finish…"), "refresh");
        const result = admitted.ok ? await bridge("refresh", null, lookupId, () => progress("Refreshing New York connection…")) : admitted;
        progress(result.ok ? "New York verification succeeded. The connection has been refreshed." : recoveryMessage(result.reason, result.retryAt));
        verified = result.ok === true;
        return result;
      } finally {
        await bridge("finish", null, lookupId);
        if (verified) window.dispatchEvent(new CustomEvent("ccny-connection-refreshed"));
      }
    })().finally(() => { refreshing = null; if (button) button.disabled = activeLookups > 0; });
    return refreshing;
  }
  let lookupTail = Promise.resolve();
  function lookup(input) {
    const pending = lookupTail.then(() => performLookup(input));
    lookupTail = pending.catch(() => {});
    return pending;
  }
  async function performLookup({ organization_name, ein, email, admin_passcode, device_id, onProgress, alternate_names, identity_review_token, purpose = "registration", state: registryState = "NY", signal }) {
    signal?.throwIfAborted();
    const label = {NY:"New York",IL:"Illinois",GA:"Georgia"}[registryState];
    const officeEvidence = registryState === "NY" && purpose === "registration" && arguments[0]?.mode !== "sales" ? window.CCIdentity?.officeEvidence?.() : "";
    if (!label) throw new Error("Unsupported browser registry");
    const supported = c => compatible(c) && (registryState === "NY" || c.capabilities?.includes("il-ga-public-dom-v1") && c.capabilities?.includes("il-ga-complete-search-v2") && c.capabilities?.includes("il-session-reuse-v1") && c.capabilities?.includes("il-large-pages-v1")) && (registryState !== "GA" || c.capabilities?.includes("ga-exempt-record-v1") && c.capabilities?.includes("ga-legacy-rows-v1")) && (registryState !== "IL" || c.capabilities?.includes("il-dom-events-v1"));
    if (refreshing) {
      onProgress?.("New York: waiting for the connection refresh. Other states can continue.");
      await refreshing;
    }
    signal?.throwIfAborted();
    activeLookups++;
    const refreshButton = document.querySelector("[data-connector-refresh]");
    if (refreshButton) refreshButton.disabled = true;
    const credentials = { email, admin_passcode, device_id };
    let checkToken = "";
    let retainedTennesseeReview = null;
    let alEvidenceDeadline = 0;
    let lookupId = crypto.randomUUID().replaceAll("-", "");
    let connected = false, recoveryUsed = false;
    async function api(fields, cleanup = false) {
      const timeout = AbortSignal.timeout(45000);
      const requestStarted = Date.now();
      let requestPhase = 'serialize', requestStatus = null;
      try {
      const requestBody = JSON.stringify({ ...credentials, ...fields });
      requestPhase = "send";
      const endpoint = API + "/api/ny-connector";
      const requestOptions = {
        method: "POST", headers: { "Content-Type": "application/json" },
        signal: ["capture_empty","capture_selected"].includes(fields.action) ? AbortSignal.any([...(signal ? [signal] : []),timeout,AbortSignal.timeout(Math.max(1,alEvidenceDeadline-Date.now()))]) : signal && !cleanup ? AbortSignal.any([signal, timeout]) : timeout, body: requestBody
      };
      // Small, image-free GA advances contain completed public evidence, not
      // a state lookup. A stalled delivery may replay once; the original 45s
      // total deadline and caller cancellation still bound both sends.
      let handoffReplayed = false;
      const smallGaAdvance = ORIGIN === "https://charityclarity-final-four-29-2.onrender.com"
        && registryState === "GA" && fields.action === "advance" && !cleanup
        && fields.evidence && !fields.state_snapshot && requestBody.length <= 65536;
      let response;
      if (smallGaAdvance) {
        const firstDelivery = AbortSignal.timeout(10000);
        try {
          response = await fetch(endpoint, {...requestOptions,
            signal:AbortSignal.any([requestOptions.signal,firstDelivery])});
        } catch (error) {
          if (!firstDelivery.aborted || timeout.aborted || signal?.aborted) throw error;
          handoffReplayed = true;
          onProgress?.(`${label}: resubmitting the completed browser result once.`,
            {state:registryState,stage:"master response retry",action:"advance",reason:"DELIVERY_HEADERS_TIMEOUT"});
          response = await fetch(endpoint,requestOptions);
        }
      } else response = await fetch(endpoint, requestOptions);
      // A signed NY advance replays the same saved public evidence; it does
      // not perform another browser search. Recover one gateway failure using
      // the exact request and the original timeout/abort signal.
      if (registryState === "NY" && fields.action === "advance" && !cleanup
          && !handoffReplayed && [502,503,504,520,522,524].includes(response.status)
          && !timeout.aborted && !signal?.aborted) {
        onProgress?.("New York: resubmitting the completed browser result once.",
          {state:"NY",stage:"master response retry",action:"advance",http_status:response.status});
        response = await fetch(endpoint, requestOptions);
      }
      requestStatus = response.status; requestPhase = "decode";
      const payload = await response.json();
      requestPhase = "status";
      if (!response.ok) throw new Error(payload.error || `The ${label} browser check could not be completed.`);
      return payload;
      } catch (error) {
        // Record only public control-flow facts. Never export payloads,
        // credentials, signed continuations, or arbitrary exception text.
        if (registryState === 'NY' && fields.action === 'advance' && requestPhase !== 'serialize')
          error.ccRegistryHandoffFailed = true;
        if (!cleanup) try {
          const reason = signal?.aborted ? 'CALLER_ABORTED' : timeout.aborted ? 'API_TIMEOUT'
            : requestPhase === 'serialize' ? 'API_SERIALIZATION_FAILED'
            : requestPhase === 'decode' ? 'API_RESPONSE_DECODE_FAILED'
            : requestPhase === 'status' ? 'API_HTTP_REJECTED' : 'API_SEND_FAILED';
          onProgress?.(`${label}: browser result submission failed.`, {
            state:registryState,stage:'master request failed',action:fields.action,reason,
            http_status:requestStatus,
            diagnostic:{phase:requestPhase,elapsed_seconds:(Date.now()-requestStarted)/1000,
              error_type:['TypeError','SyntaxError','AbortError','TimeoutError','Error'].includes(error?.name)?error.name:'OtherError',
              caller_aborted:!!signal?.aborted,timeout_aborted:timeout.aborted}
          });
        } catch { /* Observation must not change the original outcome. */ }
        throw error;
      }
    }
    try {
      let connection = await bridge("ping", null, null, null, null, signal);
      // A sleeping/busy extension can miss one readiness response. Retry only
      // this read-only handshake once, before acquiring or starting any check.
      if (!connection.ok && connection.reason === "NY_CONNECTOR_UNAVAILABLE") {
        connection = await bridge("ping", null, null, null, null, signal);
      }
      const alEvidenceProtocol = registryState === "AL" ? ["al-selected-capture-v1","al-final-empty-v1"].find(cap => connection.capabilities?.includes(cap)) : null;
      let acquired = connection;
      if (supported(connection)) {
        connected = true;
        onProgress?.(`${label}: waiting for the browser connector. Other states can continue.`);
        acquired = await bridge("acquire", null, lookupId, progress => onProgress?.(progress.reconnecting ? `${label}: reconnecting and keeping your place in the queue. Other states can continue.` : `${label}: waiting in the browser queue (position ${progress.position}). Other states can continue.`), registryState === "NY" ? null : registryState, signal, alEvidenceProtocol);
      }
      // Start the signed continuation only after queue admission. Waiting cannot
      // consume the master's five-minute evidence lifetime.
      const evidenceProtocol = registryState === "NV" && connection.capabilities?.includes("nv-contains-empty-v1")
        ? "nv-contains-empty-v1" : registryState === "NC" && connection.capabilities?.includes("nc-selected-history-v1")
        ? "nc-selected-history-v1" : alEvidenceProtocol;
      let state = await api({ action: "start", state: registryState, ...(evidenceProtocol ? {evidence_protocol:evidenceProtocol}:{}), organization_name, ein, purpose, ...(officeEvidence ? {office_evidence:officeEvidence} : {}), ...(identity_review_token ? {identity_review_token} : {}), recovery_protocol: "il-fresh-page-v1", ...(Array.isArray(alternate_names) ? {alternate_names} : {}), connector_version: supported(connection) ? connection.version : "0.2.1" });
      checkToken = state.check_token || "";
      if (!supported(connection) && state.phase === "search") {
        state = await api({ action: "fail", check_token: checkToken, reason: connection.ok ? "NY_CONNECTOR_UPDATE_REQUIRED" : "NY_CONNECTOR_UNAVAILABLE" });
        await setup();
      }
      if (supported(connection) && !acquired.ok && state.phase === "search") {
        state = await api({ action: "fail", check_token: checkToken, reason: acquired.reason });
      }
      if (acquired.ok && supported(connection)) onProgress?.(`${label}: checking the registry.`);
      let count = 0;
      let lookupDeadline = Date.now() + Math.min(300000, Number.isFinite(state.lookup_remaining_ms) ? Math.max(0,state.lookup_remaining_ms) : 300000);
      // The master owns IL/GA query capacity. A second fixed UI cap previously
      // truncated valid reviewed-name plans even after the backend cap was fixed.
      while (state.phase === "search" && (registryState !== "NY" || count++ < 10)) {
        if (registryState !== "NY" && Date.now() >= lookupDeadline) {
          state = await api({ action: "fail", check_token: checkToken, reason: "NY_CONNECTOR_TIMEOUT" });
          break;
        }
        checkToken = state.check_token;
        if (registryState === "TN" && state.tn_partial_review?.state === "TN")
          retainedTennesseeReview = state.tn_partial_review;
        if (state.recovery) {
          if (Number.isFinite(state.lookup_remaining_ms)) lookupDeadline = Math.min(lookupDeadline, Date.now()+Math.max(0,state.lookup_remaining_ms));
          // The master alone authorizes one fresh Illinois transport. Keep the
          // same signed check, completed evidence, and original wall-clock cap.
          if (registryState !== "IL" || recoveryUsed || state.recovery.action !== "fresh_browser" || state.recovery.attempt !== 1) {
            state = await api({action:"fail",check_token:checkToken,reason:"NY_CONNECTOR_INCOMPLETE"});
            break;
          }
          recoveryUsed = true;
          onProgress?.("Illinois: verification stalled. Reopening the state page once and resuming this check.");
          let finished = await bridge("finish", null, lookupId);
          // A failed worker job closes itself. Its disconnect can race the
          // first finish request; repeat this idempotent cleanup once and
          // require its acknowledgement before acquiring a new transport.
          if (!finished.ok && finished.reason === "NY_CONNECTOR_INTERRUPTED")
            finished = await bridge("finish", null, lookupId);
          if (!finished.ok) {
            state = await api({action:"fail",check_token:checkToken,reason:finished.reason});
            break;
          }
          connected = false;
          signal?.throwIfAborted();
          lookupId = crypto.randomUUID().replaceAll("-", "");
          connected = true;
          // Queue admission for recovery also consumes the original budget.
          const recoverySignal = AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(Math.max(1, lookupDeadline-Date.now()))]);
          try {
            acquired = await bridge("acquire", null, lookupId, () => onProgress?.("Illinois: waiting to resume after verification recovery."), "IL", recoverySignal);
          } catch (error) {
            signal?.throwIfAborted();
            state = await api({action:"fail",check_token:checkToken,reason:"NY_CONNECTOR_TIMEOUT"});
            break;
          }
          if (!acquired.ok || Date.now() >= lookupDeadline) {
            state = await api({action:"fail",check_token:checkToken,reason:acquired.ok ? "NY_CONNECTOR_TIMEOUT" : acquired.reason});
            break;
          }
        }
        connected = true;
        let completed;
        try {
          const searchSignal = recoveryUsed ? AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(Math.max(1, lookupDeadline-Date.now()))]) : signal;
          completed = await bridge("search", state.query, lookupId, progress => onProgress?.(progress.reconnecting ? `${label}: reconnecting and resuming this check. Other states can continue.` : progress.recovering ? "New York: refreshing the connection, then retrying this check. Other states can continue." : registryState === 'NV' && progress.nv_diagnostic && !progress.retrying ? `${label}: checking the registry.` : `${label}: the registry requested a pause. Retrying automatically.`), null, searchSignal);
        } catch (error) {
          signal?.throwIfAborted();
          if (!recoveryUsed) throw error;
          completed = {ok:false,reason:"NY_CONNECTOR_TIMEOUT"};
        }
        state = completed.ok
          ? await api({ action: "advance", check_token: checkToken, query_id: state.query_id, evidence: completed.evidence, state_snapshot: completed.state_snapshot })
          : await api({ action: "fail", check_token: checkToken, query_id: state.query_id, reason: completed.reason });
      }
      if (registryState === "AL" && alEvidenceProtocol && ["capture_empty","capture_selected"].includes(state.phase) && state.result?.state === "AL") {
        const settled = state.result;
        alEvidenceDeadline = lookupDeadline;
        checkToken = state.check_token;
        const captureStarted = Date.now();
        onProgress?.("Alabama: saving the completed state result.",{state:registryState,stage:"evidence capture started"});
        try {
          const left = Math.max(1,Math.min(15000,lookupDeadline-Date.now(),Number(state.lookup_remaining_ms)||1));
          const captureSignal = AbortSignal.any([...(signal ? [signal] : []),AbortSignal.timeout(left)]);
          const captured = await bridge(state.phase,state.query,lookupId,null,null,captureSignal);
          onProgress?.("Alabama: state evidence capture returned.",{state:registryState,stage:"evidence capture returned",elapsed_ms:Date.now()-captureStarted,ok:captured.ok===true,has_snapshot:!!captured.state_snapshot,...(Array.isArray(captured.trial_diagnostics)?{trial_diagnostics:captured.trial_diagnostics}:{})});
          state = await api({action:state.phase,check_token:checkToken,query_id:state.query_id,...(captured.ok && captured.state_snapshot ? {state_snapshot:captured.state_snapshot}:{})});
        } catch(error) {
          signal?.throwIfAborted();
          onProgress?.("Alabama: original result retained; optional evidence unavailable.",{state:registryState,stage:"evidence capture incomplete",elapsed_ms:Date.now()-captureStarted});
          state = {phase:"complete",result:settled};
        }
      }
      if (state.phase !== "complete" || !state.result || state.result.state !== registryState) throw new Error(`${label} did not return a complete result.`);
      return state.result;
    } catch (error) {
      if (retainedTennesseeReview && signal?.aborted && signal.reason?.name === "TimeoutError")
        return retainedTennesseeReview;
      throw error;
    } finally {
      const cleanupReceipt = connected ? await bridge("finish", null, lookupId) : null;
      if (checkToken) api({ action: "cancel", check_token: checkToken }, true).catch(() => {});
      onProgress?.("");
      activeLookups--; if (refreshButton) refreshButton.disabled = !!refreshing || activeLookups > 0;
      if (connected && signal?.aborted && cleanupReceipt?.cleanup_complete !== true)
        throw Object.assign(new Error("Browser cleanup was not confirmed."), {stopCleanupFailed:true});
    }
  }
  window.CCNYConnector = Object.freeze({ setup, lookup, refresh });
})();
