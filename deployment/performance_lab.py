"""Isolated 29.2 entry point; all state checks use the master.

This deployment-only boundary supplies private authentication, local static
assets and telemetry. It is not a state adapter or a replacement status engine.
The same isolated pool may serve permanent staging when its identity validates;
it must never be used to start the protected old staging or production services.
"""
import base64
import hmac
import io
import json
import mimetypes
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import parse_qs, parse_qsl, unquote, urlparse, urlunparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deployment.lab_identity import configured_lab_origin, trial_identity, trial_access_expired, TRIAL_RELEASE_LABEL
from deployment import staging_browser_sign_in

LAB_ORIGIN = configured_lab_origin()
LAB_SERVICE_ID = 'srv-d8u0hsu7r5hc73aqfsg0'
DISABLED_CONNECTIONS = (
    'CE_SINGLE_STATE_OVERFLOW_API_URL', 'CE_SINGLE_STATE_OVERFLOW_API_URLS',
    'CE_BATCH_FANOUT_API_URL', 'CE_BATCH_FANOUT_API_URLS',
    'CE_WI_SIDECAR_URL', 'CE_NM_STATUS_SIDECAR_URL',
    'CE_GA_SIDECAR_URL', 'CE_LEAD_LOG_WEBHOOK_URL',
)


def validate_environment(env):
    isolated = env.get('CE_FINAL_FOUR_TRIAL') == '1' or env.get('CE_PERMANENT_STAGING') == '1'
    trial = trial_identity(env) if isolated else None
    if isolated and trial is None:
        raise RuntimeError('29.2 requires its own API, worker and queue database')
    if env.get('PUBLIC_BASE_URL') != LAB_ORIGIN:
        raise RuntimeError('Performance entry point requires its isolated lab origin')
    service = env.get('RENDER_SERVICE_ID', LAB_SERVICE_ID)
    worker_allowed = (env.get('CE_LAB_ROLE') == 'worker'
        and service == env.get('CE_LAB_WORKER_SERVICE_ID')
        and env.get('RENDER_SERVICE_NAME') == 'charityclarity-performance-lab-worker-1')
    if trial is None and service != LAB_SERVICE_ID and not worker_allowed:
        raise RuntimeError('Performance entry point refuses another Render service')
    if service in ('srv-d8a38lnavr4c73d4ib30', 'srv-d82afqjrjlhs738j7or0'):
        raise RuntimeError('A protected staging service is never a lab worker')
    if not env.get('CE_APP_VERSION', '').endswith('-performance-lab'):
        raise RuntimeError('Performance version label required')
    if len(env.get('CE_LAB_ACCESS_KEY', '')) < 40:
        raise RuntimeError('A separate strong lab access key is required')
    if env.get('CE_STAGING_ACCESS_REQUIRED') != '1' or env.get('CE_PUBLIC_SINGLE_STATE_ONLY') != '1':
        raise RuntimeError('Private single-state access boundary required')
    if env.get('CE_BATCH_FANOUT_SINGLE_STATE_LOOKUPS') != '0':
        raise RuntimeError('Lab fanout must be disabled for the baseline')
    for key in DISABLED_CONNECTIONS:
        if env.get(key) != '':
            raise RuntimeError('Connection must be explicitly disabled: ' + key)
    if trial is None and env.get('CE_LAB_DURABLE_QUEUE') == '1':
        database = urlparse(env.get('CE_LAB_DATABASE_URL', ''))
        if database.scheme not in ('postgres', 'postgresql') or database.hostname not in (
            'dpg-dar6utvavr4c7380ou60-a', 'dpg-dar6utvavr4c7380ou60-a.oregon-postgres.render.com'
        ) or database.path != '/cc_performance_lab':
            raise RuntimeError('Durable queue requires the isolated lab database')


def valid_authorization(header, key):
    if header.startswith('Bearer '):
        candidate = header[7:]
    elif header.startswith('Basic '):
        try:
            user, candidate = base64.b64decode(header[6:], validate=True).decode().split(':', 1)
        except (ValueError, UnicodeError):
            return False
        if user != 'lab':
            return False
    else:
        return False
    return hmac.compare_digest(candidate.encode(), key.encode())


def blocked_app_host(host):
    host = str(host).lower().rstrip('.')
    return (host == 'compliance-express.com' or host.endswith('.compliance-express.com')
            or host.endswith('.onrender.com') or host.endswith('.trycloudflare.com'))


def install_http_egress_guard():
    # A second defense against accidentally reusing an application helper.
    # State registries and public IRS sources retain their existing paths.
    def audit(event, args):
        if event == 'socket.getaddrinfo' and blocked_app_host(args[0]):
            raise PermissionError('Performance lab cannot call an application environment')
    sys.addaudithook(audit)




def bind_il_replies(text):
    replacements = [('  function bridge(action, query, lookupId, onProgress, intent, signal, evidenceProtocol) {',
      '  function bridge(action, query, lookupId, onProgress, intent, signal, evidenceProtocol) {\n'
      "    if (['acquire','finish'].includes(action) && ilReplyOwners.has(lookupId)) intent = ilReplyIntents.get(lookupId) || 'IL';\n", 1),
     ('  const waiting = new Map();',
      '  const waiting = new Map();\n'
      '  const ilReplyOwners = new Map(); const ilReplyIntents = new Map();\n'
      '  const validIlTransport = (m, task) => {\n'
      '    const t=m.il_transport;\n'
      "    return t?.protocol==='il-bound-replies-v1'\n"
      "      && /^[a-p]{32}$/.test(t.extension_id||'')\n"
      '      && t.lookup_id===task.ilLookup\n'
      '      && (!task.ilOwner || t.extension_id===task.ilOwner);\n'
      '  };',
      1),
     ('    waiting.delete(m.id); clearTimeout(task.timer); task.resolve(m);',
      '    const d=m.workflow_delivery;\n'
      '    const observed=d?.schema===1?{...m,workflow_delivery:{schema:1,\n'
      '      worker_post_epoch_seconds:Number.isFinite(d.worker_post_epoch_seconds)?d.worker_post_epoch_seconds:null,\n'
      '      bridge_received_epoch_seconds:Number.isFinite(d.bridge_received_epoch_seconds)?d.bridge_received_epoch_seconds:null,\n'
      '      bridge_post_epoch_seconds:Number.isFinite(d.bridge_post_epoch_seconds)?d.bridge_post_epoch_seconds:null,\n'
      '      frontend_received_epoch_seconds:Date.now()/1000,\n'
      '      bridge_visibility:["visible","hidden"].includes(d.bridge_visibility)?d.bridge_visibility:"unknown",\n'
      '      frontend_visibility:document.visibilityState}}:m;\n'
      '    waiting.delete(m.id); clearTimeout(task.timer); task.resolve(observed);',1),
     ('    if (m.progress) { task.onProgress?.(m); return; }',
      '    if (task.ilBound && !validIlTransport(m,task)) return;\n'
      '    if (m.progress) { task.onProgress?.(m); return; }',
      1),
     ('      waiting.set(id, { resolve: complete, timer, onProgress });',
      "      const ilBound = ['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(intent) || ['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(query?.state) || ilReplyOwners.has(lookupId);\n"
      '      waiting.set(id, {resolve:complete,timer,onProgress,ilBound,\n'
      '        ilLookup:lookupId || null,ilOwner:ilReplyOwners.get(lookupId) || null});',
      1),
     ('      let connection = await bridge("ping", null, null, null, null, signal);',
      '      let connection = await bridge("ping", null, null, null, ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) ? registryState : null, '
      'signal);',
      1),
     ('        connection = await bridge("ping", null, null, null, null, signal);',
      '        connection = await bridge("ping", null, null, null, ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) ? registryState : null, '
      'signal);',
      1),
     ('      let acquired = connection;',
      "      if (['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(registryState) && connection.ok)\n"
      '        (ilReplyOwners.set(lookupId,connection.il_transport.extension_id), ilReplyIntents.set(lookupId,registryState));\n'
      '      let acquired = connection;',
      1),
     ('          connected = false;',
      '          ilReplyOwners.delete(lookupId); ilReplyIntents.delete(lookupId);\n          connected = false;',
      1),
     ('          lookupId = crypto.randomUUID().replaceAll("-", "");',
      '          lookupId = crypto.randomUUID().replaceAll("-", "");\n'
      "          if (['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(registryState)) (ilReplyOwners.set(lookupId,connection.il_transport.extension_id), ilReplyIntents.set(lookupId,registryState));",
      1),
     ('      const cleanupReceipt = connected ? await bridge("finish", null, lookupId) : null;',
      '      const cleanupReceipt = connected ? await bridge("finish", null, lookupId) : null;\n      ilReplyOwners.delete(lookupId); ilReplyIntents.delete(lookupId);',
      1)]
    for before, after, count in replacements:
        if text.count(before) != count:
            raise RuntimeError("IL reply binding source changed")
        text = text.replace(before, after)
    return text


def final_four_asset(name, text):
    """Trial-only presentation/transport assembly; no registry interpretation."""
    identity = trial_identity()
    if not identity:
        return text
    def replace(old, new, count=1):
        nonlocal text
        if text.count(old) != count:
            raise RuntimeError('29.2 asset no longer matches the approved template: ' + name)
        text = text.replace(old, new)
    if name == 'index.html':
        import re
        if os.environ.get('CE_PERMANENT_STAGING') == '1':
            access_script = (ROOT / 'deployment' / 'staging-access.js').read_text(encoding='utf-8')
            replace("states,aliases:runAlternateNames,mode:'standard',signal,userStop:!!signal,",'''states,aliases:runAlternateNames,mode:'standard',signal,userStop:!!signal,
          onRecovery:message=>{
            let note=document.getElementById('okRecoveryProgress');
            if(!message){note?.remove();return;}
            if(!note){note=document.createElement('p');note.id='okRecoveryProgress';note.setAttribute('role','status');progressBar.parentElement.after(note);}
            note.textContent=message;
          },''')
            replace('</head>', '<script>' + access_script + '</script></head>')
            replace('</body>', '<link rel="stylesheet" href="/tn-extensions-demo.css?v=29.2RZ"><script src="/tn-extension-portal-rehearsal.js?v=29.2RZ"></script><script src="/tn-extensions-demo.js?v=29.2TJ"></script></body>')
            replace('      resultPanel.classList.remove("hidden");', '      resultPanel.classList.remove("hidden");\n      window.CCTennesseeExtensions?.render(results);')
        replace('id="errorBox" class=', 'id="errorBox" role="alert" class=')
        replace('      if (nyResultRefresh) return;', '      if (nyResultRefresh || connectorPreflightPending) return;')
        replace('    let runAlternateNames = [];', '    let runAlternateNames = [];\n    let connectorPreflightPending = false;')
        replace('    window.addEventListener("cc-identity-change", () => {', '    window.addEventListener("cc-identity-change", () => {\n      if (connectorPreflightPending) return;')
        replace('      runAlternateNames = Object.freeze', '''      const connectorStates = states.filter(state => ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(state));
      if (states.length) {
        connectorPreflightPending = true;
        const submitLabel = submitButton.textContent;
        submitButton.disabled = true;
        submitButton.textContent = "Connecting to the registry browser…";
        let readiness;
        try {
          readiness = await window.CCNYConnector?.preflight(connectorStates);
        } catch {
          // An interrupted bridge must not start a partially covered run.
        } finally {
          connectorPreflightPending = false;
          submitButton.disabled = namesRequired() && !window.CCIdentity?.ready();
          submitButton.textContent = submitButton.disabled ? "Review organization names first" : submitLabel;
        }
        if (!readiness?.ok) {
          showError(readiness?.reason === "ALERTS_CHECK_IN_PROGRESS"
            ? "An automatic Alerts check is finishing. This Aurora check has not started. Retry shortly; the two checks will run separately."
            : readiness?.reason === "NY_CONNECTOR_UPDATE_REQUIRED"
            ? "The registry browser connector needs an update. This check did not start."
            : "Couldn’t connect to the registry browser connector. This check did not start. Make sure the CharityClarity extension is enabled, then retry.");
          const retry = document.createElement("button");
          retry.type = "button";
          retry.className = "ml-2 underline font-semibold";
          retry.textContent = readiness?.reason === "ALERTS_CHECK_IN_PROGRESS" ? "Retry check" : "Retry connectors";
          retry.addEventListener("click", () => form.requestSubmit());
          errorBox.append(" ", retry);
          retry.focus();
          return;
        }
        if (organizationNameValue !== organizationName.value.trim() || einValue !== ein.value.trim()
          || registryMatchingName !== (window.CCIdentity?.matchingName?.() || organizationName.value.trim())
          || emailValue !== email.value.trim() || states.join(",") !== selectedStates().join(",")
          || (namesRequired() && !window.CCIdentity?.ready())) {
          await window.CCNYConnector?.release();
          return showError("The check details changed while connecting. Review them and run again.");
        }
      }
      runAlternateNames = Object.freeze''')
        replace('        runController = null;', '        await window.CCNYConnector?.release();\n        runController = null;')
        replace('    async function retryStateResult(original) {', '''    async function foregroundResultAction(original, action) {
      const readiness = await window.CCNYConnector?.preflight([original.state]);
      if (!readiness?.ok) throw new Error(readiness?.reason === "ALERTS_CHECK_IN_PROGRESS"
        ? "An automatic Alerts check is finishing. Retry shortly; this state check has not started."
        : "The registry browser connector is unavailable. This state check has not started.");
      try { return await action(); } finally { await window.CCNYConnector.release(); }
    }
    async function retryStateResult(original) {
      return foregroundResultAction(original, () => retryStateResultOwned(original));
    }
    async function retryStateResultOwned(original) {''')
        replace('    async function reviewIdentity(original, candidateId, action) {', '''    async function reviewIdentity(original, candidateId, action) {
      return foregroundResultAction(original, () => reviewIdentityOwned(original, candidateId, action));
    }
    async function reviewIdentityOwned(original, candidateId, action) {''')
        replace('      nyResultRefresh = true;', '      nyResultRefresh = true;\n      let refreshForeground = false;')
        replace('        const result = await requestSingleState(input.apiBase,', '''        const readiness = await window.CCNYConnector?.preflight(["NY"]);
        if (!readiness?.ok) return showError("A scheduled check or browser reconnection is still finishing. Retry New York shortly.");
        refreshForeground = true;
        const result = await requestSingleState(input.apiBase,''')
        replace('      } finally { nyResultRefresh = false; submitButton.disabled = false; }', '      } finally { if (refreshForeground) await window.CCNYConnector?.release(); nyResultRefresh = false; submitButton.disabled = false; }')
        label = re.search(r'<label[^>]*><input type="checkbox" name="states" value="AK"[^>]* /> <span>Alaska</span></label>', text)
        if not label: raise RuntimeError('Missing approved state selector template')
        # Keep the existing selector's alphabetical display order. Its layout
        # does not control the separately sorted execution order.
        additions = [label[0].replace('value="AK"', 'value="'+state+'"').replace('>Alaska<', '>'+title+'<')
                     for state, title in [('AL','Alabama'),('NC','North Carolina'),('NV','Nevada'),('TN','Tennessee')]]
        selector = re.compile(r'<label[^>]*><input type="checkbox" name="states" value="[A-Z]{2}"[^>]* /> <span>[^<]+</span></label>')
        choices = list(selector.finditer(text))
        if len(choices) != 34:
            raise RuntimeError('29.2 state selector no longer matches the approved template')
        labels = [match[0] for match in choices] + additions
        labels.sort(key=lambda value: re.search(r'<span>([^<]+)</span>', value)[1].casefold())
        text = text[:choices[0].start()] + '\n\n                  '.join(labels) + text[choices[-1].end():]
        replace('!["IL", "GA"].includes(state)', '!["NY", "IL", "GA", "AL", "NC", "NV", "TN", "NM", "MS"].includes(state)')
        replace('["NY", "IL", "GA"].includes(state)', '["NY", "IL", "GA", "AL", "NC", "NV", "TN", "NM", "MS"].includes(state)')
        replace('!["NY", "IL", "GA", "AL", "NC", "NV", "TN", "NM", "MS"].includes(state)',
                '!["NY", "IL", "GA", "AL", "NC", "NV", "TN", "NM", "MS"].includes(state) && !(state === "ND" && mode === "standard" && window.CCNYConnector?.firststopReady?.())')
        replace('if (["NY", "IL", "GA", "AL", "NC", "NV", "TN", "NM", "MS"].includes(state) && window.location.origin',
                'if ((["NY", "IL", "GA", "AL", "NC", "NV", "TN", "NM", "MS"].includes(state) || state === "ND" && mode === "standard" && window.CCNYConnector?.firststopReady?.()) && window.location.origin')
        replace('alternateNames = runAlternateNames, {signal} = {}', 'alternateNames = runAlternateNames, {signal,mode="standard",onTennesseeAdmission,onTennesseeProgress} = {}')
        replace('alternate_names: alternateNames, signal,', 'alternate_names: alternateNames, signal, mode, onTennesseeAdmission, onTennesseeProgress,')
        replace('externalLookup:(state,names,signal)=>requestSingleState(API_BASE,einValue,emailValue,state,organizationNameValue,false,names,{signal})',
                'externalLookup:(state,names,signal,onTennesseeAdmission,onTennesseeProgress)=>requestSingleState(API_BASE,einValue,emailValue,state,organizationNameValue,false,names,{signal,onTennesseeAdmission,onTennesseeProgress})')
        # Trial-only, in-memory diagnostics for incomplete public browser
        # lookups. This does not change registry requests or results.
        replace('            onProgress: (message) => {', '''            onProgress: (message, detail) => {
              if (detail && ["NY", "AL", "NM", "MS", "IL", "NV", "GA", "NC", "TN", "ND"].includes(detail.state)) {
                if(detail.workflow_observation) {
                  const diagnostic=detail.workflow_observation;
                  const store=window.__CCWorkflowObservations ||= {};
                  const key=diagnostic.lookup_id||detail.lookup_id||detail.state;
                  if(Object.keys(store).length<100 || Object.hasOwn(store,key))store[key]=diagnostic;
                  else window.__CCWorkflowObservationOverflow=true;
                }
                const events = window.__CCLabStateTrace ||= [];
                events.push({at: Date.now(), state: detail.state, stage: detail.stage || "", lookup_id:detail.lookup_id||null, query_id:detail.query_id||null,
                  action: detail.action || "", operation: detail.query?.operation || "",
                  query: detail.query?.name || "", reason: detail.reason || "",
                  ny_phase: detail.ny_phase || "", http_status: detail.http_status ?? null,
                  phase: detail.phase || "", diagnostic: detail.diagnostic || null,
                  page_visibility: detail.page_visibility || "",
                  ny_diagnostics: Array.isArray(detail.ny_diagnostics) ? detail.ny_diagnostics.slice(-32).map(e => ({
                    stage:["verify","search","detail"].includes(e?.stage)?e.stage:"unknown",
                    event:["click","response","network_error","timeout","reuse"].includes(e?.event)?e.event:"unknown",
                    elapsed_ms:Number.isFinite(e?.elapsed_ms)?Math.max(0,Math.min(300000,Math.round(e.elapsed_ms))):null,
                    http_status:Number.isInteger(e?.http_status)&&e.http_status>=0&&e.http_status<=599?e.http_status:null,
                    visibility:["visible","hidden"].includes(e?.visibility)?e.visibility:"unknown"
                  })) : null,
                  workflow_delivery: detail.workflow_delivery || null,
                  trial_diagnostics: Array.isArray(detail.trial_diagnostics)
                    ? detail.trial_diagnostics.slice(-120) : null,
                  il_dom: Array.isArray(detail.il_dom) ? detail.il_dom : null,
                  nv_readiness: detail.nv_readiness || null,
                  nv_filings: detail.nv_filings || null});
                if (events.length > 2000) events.splice(0, events.length - 2000);
                let traceNode = document.getElementById("cc-lab-state-trace");
                if (!traceNode) {
                  traceNode = document.createElement("script");
                  traceNode.id = "cc-lab-state-trace";
                  traceNode.type = "application/json";
                  document.body.appendChild(traceNode);
                }
                traceNode.textContent = JSON.stringify(events);
              }''')
        # A new main run replaces the displayed results. Its diagnostics should
        # start at the same boundary. Row retries continue using the current run.
        replace('      startElapsedTimer();', '''      window.__CCLabStateTrace = [];
      document.getElementById("cc-lab-state-trace")?.remove();
      resultPanel.classList.add("hidden");
      resultRows.replaceChildren();
      startElapsedTimer();''')
        # Preserve first-pass diagnostics outside the human-facing worksheets.
        replace('      const diagnostics = null;', '''      const diagnostics = {
        schema:"cc-lab-trace-v1",exported_at:new Date().toISOString(),
        events:Array.isArray(window.__CCLabStateTrace)?window.__CCLabStateTrace:[],
        workflow_observations:window.__CCWorkflowObservations||{},
        observation_overflow:window.__CCWorkflowObservationOverflow===true
      };''')
        replace('          result.status_reason = "NY_CONNECTOR_UNAVAILABLE";', '''          result.status_reason = "NY_CONNECTOR_UNAVAILABLE";
          result.reviewed_alternate_names = [...alternateNames];''')
        environment_label = 'Staging' if identity.get('permanent_staging') else 'Isolated Trial'
        replace('v2026.09.29.1 &middot; Staging', 'v2026.09.'+TRIAL_RELEASE_LABEL+' &middot; '+environment_label)
    elif name == 'organization-identity.js':
        # Discovery uses the same explicit private credential as state checks.
        replace('headers: {"Content-Type": "application/json"}',
                'headers: {"Content-Type": "application/json", "Authorization": "Bearer " + config.admin_passcode}')
        # The server returns partial evidence by 28 seconds; stop the browser
        # at 30 seconds so a stalled transport cannot extend discovery.
        replace('setTimeout(() => controller.abort(), 70000)', 'setTimeout(() => controller.abort(), 30000)')
    elif name == 'optimized-workflows.js':
        # Only regular progress polls acknowledge rows already in the page.
        # The final evidence reconciliation and stop polls still request a full snapshot.
        replace("try{progress=await call('poll',update);",
                "const received_states=[...results.keys()].filter(state=>!external.includes(state));\n"
                "          try{progress=await call('poll',{...update,received_states});")
        # User-approved Sales contract: entered name/EIN, no alias preparation.
        # Keep the protected staging template unchanged.
        replace("states, aliases=[], mode='standard', credentials,", "states, aliases:providedAliases=[], mode='standard', credentials,")
        replace("    const results=new Map(), external=states.filter(s=>s==='IL'||s==='GA');", '''    const runStarted=Date.now();
    const trace=(stage,detail={})=>{
      const events=window.__CCLabStateTrace ||= [];
      if(stage==='workflow started') {
        window.__CCWorkflowObservations={};window.__CCWorkflowObservationOverflow=false;
        window.__CCWorkflowObservationRun={started_epoch_seconds:runStarted/1000};
      }
      events.push({at:Date.now(),state:"*",stage,elapsed_ms:Date.now()-runStarted,...detail});
      if(events.length>2000)events.splice(0,events.length-2000);
    };
    trace("workflow started",{mode,states:[...states]});
    const results=new Map(), external=states.filter(s=>s==='IL'||s==='GA');''')
        replace('      results.set(result.state,result);onResult(result);', '''      results.set(result.state,result);
      const recordAttempts = ['PA','DC','FL','MI'].includes(result.state);
      const attempts = recordAttempts && Array.isArray(result.source_attempts)
        ? result.source_attempts.filter(x=>x && typeof x==='object').slice(-12).map(x=>({
          step:x.step || x.source, complete:x.complete, http_status:x.http_status,
          failure_kind:x.failure_kind, row_count:x.row_count, attempt:x.attempt,
          elapsed_seconds:x.elapsed_seconds ?? x.seconds, observed_phase:x.observed_phase,
          started_seconds:x.started_seconds, response_seconds:x.response_seconds,
          completed_seconds:x.completed_seconds,
        })) : [];
      trace("state result",{state:result.state,status:result.status||"",reason:result.status_reason||"",
        reason_code:result.reason_code||"",evidence_link_present:!!result.evidence_url,
        ...(attempts.length?{source_attempts:attempts}:{}),
        ...(result.state==='AL' && result.al_evidence_audit?{al_evidence_audit:result.al_evidence_audit}:{}),
        ...(result.state==='NV' && result.nv_capture_audit?{nv_capture_audit:result.nv_capture_audit}:{}),
        ...(result.state==='MI' && result.group_lookup_timing?{group_lookup_timing:result.group_lookup_timing}:{})});
      const observed=window.__CCWorkflowObservations ||= {};
      if(result.workflow_observation)observed['server-'+result.state]=result.workflow_observation;
      if(result.archive_observation)observed['archive-'+result.state]=result.archive_observation;
      onResult(result);''')
        replace('      connectorStarted=true;', '''      connectorStarted=true;
      const tnFirst=mode==='standard';
      const nvEarly=tnFirst && ['/', '/instant-compliance-snapshot', '/instant-compliance-snapshot/'].includes(location.pathname) &&
        new URLSearchParams(location.search).get('aurora_connector_test')!=='popup';
      const priority=nvEarly?['TN','NV']:tnFirst?['TN']:[];
      const dispatchOrder=[...priority.filter(state=>external.includes(state)),...external.filter(state=>!priority.includes(state))];
      trace("browser collectors dispatched",{states:[...dispatchOrder],collector_order:nvEarly?'tn-nv-first':tnFirst?'tn-first':'default'});''')
        replace('connector=Promise.all(external.map(async state=>{', 'connector=Promise.all(dispatchOrder.map(async state=>{')
        replace('    let connector=Promise.resolve(),connectorStarted=false;', '''    const quietTennessee = mode==='standard' && ['/', '/instant-compliance-snapshot', '/instant-compliance-snapshot/'].includes(location.pathname) &&
      new URLSearchParams(location.search).get('aurora_connector_test')!=='popup';
    const tennesseeRetryDeadline = quietTennessee ? performance.now()+120000 : 0;
    let connector=Promise.resolve(),connectorStarted=false;''')
        replace('          let result=await externalLookup(state,names,signal);', '''          let result=await externalLookup(state,names,signal);
          const diagnostic=result?.lab_diagnostic;
          if(quietTennessee && state==='TN' && result?.state==='TN' && result.success===false &&
              ['NY_CONNECTOR_TAB_READY_TIMEOUT','NY_CONNECTOR_TN_VERIFICATION_PENDING',
               'NY_CONNECTOR_TN_VERIFICATION_OR_FORM_PENDING'].includes(diagnostic?.code) &&
              diagnostic.completed_count===0 && diagnostic.pending_operation==='search' &&
              tennesseeRetryDeadline-performance.now()>=43000 && !signal?.aborted) {
            // The first search never completed. Retry the normal source check
            // in the same quiet mode, with the same names and a bounded clock.
            await new Promise(resolve=>{
              const finish=()=>{
                clearTimeout(timer);
                signal?.removeEventListener('abort',finish);
                resolve();
              };
              const timer=setTimeout(finish,3000);
              signal?.addEventListener('abort',finish,{once:true});
            });
            signal?.throwIfAborted();
            const remaining=Math.floor(tennesseeRetryDeadline-performance.now());
            if(remaining>=40000) {
              trace("quiet Tennessee retry started",{state,reason:diagnostic.code,remaining_ms:remaining});
              // Queue admission, passive verification and the existing search
              // plan share the original 120-second deadline. A second 60-second
              // cutoff discarded in-time recovery after queue/verification waits.
              const timeout=AbortSignal.timeout(remaining);
              const queue=diagnostic.code==='NY_CONNECTOR_TAB_READY_TIMEOUT' ? new AbortController() : null;
              const retrySignal=AbortSignal.any([timeout,...(signal?[signal]:[]),...(queue?[queue.signal]:[])]);
              // The existing retry needs 40 seconds to do useful work once admitted.
              // Spend only the surplus waiting for a slot. Never preempt other states.
              const admissionDeadline=tennesseeRetryDeadline-40000;
              let admitted=false;
              const completedNames=new Set();
              const expireAdmission=()=>{
                if(!admitted && !queue.signal.aborted)queue.abort(new DOMException('Tennessee retry admission expired','TimeoutError'));
              };
              const watch=queue?setTimeout(expireAdmission,Math.max(0,remaining-40000)):null;
              const onAdmission=queue?()=>{
                if(performance.now()>admissionDeadline)expireAdmission();
                retrySignal.throwIfAborted();
                admitted=true;
                clearTimeout(watch);
              }:undefined;
              try {
                const retry=await externalLookup(state,names,retrySignal,onAdmission,name=>completedNames.add(name));
                if(!queue?.signal.aborted && retry?.state===state && (!retrySignal.aborted || (!signal?.aborted &&
                    retrySignal.reason?.name==='TimeoutError' && retry.identity_review?.candidates?.length &&
                    retry.lab_diagnostic?.code==='NY_CONNECTOR_TIMEOUT'))) {
                  result=retry;
                  if(retry.success===false && diagnostic.code==='NY_CONNECTOR_TN_VERIFICATION_PENDING' &&
                      ['NY_CONNECTOR_TAB_READY_TIMEOUT','NY_CONNECTOR_TN_VERIFICATION_PENDING'].includes(retry.lab_diagnostic?.code) &&
                      retry.lab_diagnostic.completed_count===0) {
                    result={...retry,lab_diagnostic:{...retry.lab_diagnostic,prior_readiness_code:diagnostic.code}};
                    if(retry.lab_diagnostic.code===diagnostic.code){
                      const note="Tennessee kept its Search button unavailable pending browser verification on both attempts. No organization search completed. Open Tennessee's public registry and complete any verification it displays before retrying.";
                      result={...result,comments:note,source_note:note};
                    }
                  }
                }
              } catch(error) {
                if(error?.stopCleanupFailed)throw error;
                signal?.throwIfAborted();
              } finally {
                if(timeout.aborted && !signal?.aborted && completedNames.size && result.success===false &&
                    !result.identity_review?.candidates?.length) {
                  const note="Tennessee returned complete results for "+completedNames.size+
                    " search(es) on retry. The remaining search coverage was incomplete when the time limit expired.";
                  result={...result,status_reason:"NY_CONNECTOR_TN_RETRY_INCOMPLETE",comments:note,source_note:note,
                    queries_attempted:[...completedNames].map(name=>({query:{state:"TN",operation:"search",name},completed:true})),
                    lab_diagnostic:{...result.lab_diagnostic,code:"NY_CONNECTOR_TN_RETRY_INCOMPLETE",completed_count:completedNames.size}};
                }
                if(queue)clearTimeout(watch);
                if(queue?.signal.aborted && !signal?.aborted) {
                  trace("Tennessee retry admission expired",{state,reason:diagnostic.code});
                  const note="The first Tennessee search form did not open. The retry could not start with enough time remaining to search the registry.";
                  result={...result,source_note:[result.source_note,note].filter(Boolean).join(" "),comments:[result.comments||result.source_note,note].filter(Boolean).join(" ")};
                }
              }
            }
          }''')
        replace('        token=accepted.token;', '        token=accepted.token;trace("backend workflow accepted",{progressive_external_release:accepted.progressive_external_release===true});')
        replace("            try{await call('release-external');released=true;}catch{signal?.throwIfAborted();}", "            try{await call('release-external');released=true;trace('external collectors released');}catch{signal?.throwIfAborted();}")
        replace('      return states.map(state=>results.get(state));', '      trace("workflow finished",{result_count:results.size});\n      return states.map(state=>results.get(state));', 2)
        replace("    const results=new Map(),", "    const aliases=mode==='sales'?[]:providedAliases;\n    const results=new Map(),")
        replace("const needsIdentity=mode==='sales'&&external.length>0&&aliases.length===0;", "const needsIdentity=false;")
        replace('signal, onResult=()=>{}, externalLookup} = options;', 'signal, onResult=()=>{}, externalLookup, sales_cutoff_seconds} = options;')
        replace('mode,consent:true,request_id:', 'mode,...(sales_cutoff_seconds!==undefined?{sales_cutoff_seconds}:{}),consent:true,request_id:')
        if identity.get('permanent_staging'):
            replace("  async function run(options) {", '''  const flCacheKey = 'cc-fl-license-proof-v1';
  function readFlProofs() {
    try {
      const items=JSON.parse(localStorage.getItem(flCacheKey)||'[]');
      if(!Array.isArray(items))return [];
      const now=Date.now()/1000;
      return items.filter(r=>typeof r?.ein==='string' && typeof r.token==='string' &&
        typeof r.id==='string' && Number.isFinite(r.expires) && r.expires>now).slice(-40);
    } catch { return []; }
  }
  function saveFlProof(ein, proof, florida) {
    try {
      const rows=readFlProofs();
      const prior=rows.find(r=>r.ein===ein);
      if(!proof && (!prior || (florida.success!==true && !florida.confirmation_required && !florida.identity_review)
          || florida.matched_registry_identifier===prior.id))return;
      const next=rows.filter(r=>r.ein!==ein);
      if(proof && typeof proof.token==='string' && typeof proof.id==='string' && Number.isFinite(proof.expires))
        next.push({ein,token:proof.token,id:proof.id,expires:proof.expires});
      localStorage.setItem(flCacheKey,JSON.stringify(next.slice(-40)));
    } catch { /* The state check still works with browser storage unavailable. */ }
  }
  async function run(options) {''')
            replace('        submission=payload;', '''        const floridaEin=mode==='standard'&&states.includes('FL')?String(ein).replace(/\\D/g,''):null;
        if(floridaEin) {
          const prior=readFlProofs().find(r=>r.ein===floridaEin);
          if(prior)payload.fl_license_token=prior.token;
        }
        submission=payload;''')
            replace('            for(const result of progress.results)record(result);', '''            if(floridaEin) {
              const florida=progress.results.find(result=>result.state==='FL');
              if(florida)saveFlProof(floridaEin,progress.fl_license_proof,florida);
            }
            for(const result of progress.results)record(result);''')
        replace("states.filter(s=>s==='IL'||s==='GA')", "states.filter(s=>['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(s))")
        replace("headers:{'Content-Type':'application/json'}", "headers:{'Content-Type':'application/json','Authorization':'Bearer '+credentials.admin_passcode}")
        replace("external=states.filter(s=>['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(s))",
                "external=states.filter(s=>['NY','IL','GA','AL','NC','NV','TN','NM','MS'].includes(s) || s==='ND' && mode==='standard' && typeof externalLookup==='function' && window.CCNYConnector?.firststopReady?.())")
        replace('consent:true,request_id:requestId','consent:true,request_id:requestId,...(external.includes("ND")?{nd_firststop:true}:{})')
        if identity.get('permanent_staging'):
            # Use the installed Oklahoma connector on ordinary standard staging runs.
            enabled = "mode==='standard' && document.documentElement.dataset.ccOkFirstPass==='1'"
            replace("s==='ND' && mode==='standard' && typeof externalLookup", "s==='OK' && ("+enabled+") || s==='ND' && mode==='standard' && typeof externalLookup")
            replace("s==='OK' && ("+enabled+")", "s==='DC' && mode==='standard' && document.documentElement.dataset.ccDcBossSearch==='1' || s==='OK' && ("+enabled+")")
            replace('...(external.includes("ND")?', '...(external.includes("OK")?{ok_firstpass:true}:{}),...(external.includes("ND")?')
            replace('...(external.includes("OK")?', '...(external.includes("DC")?{dc_boss_firstpass:true}:{}),...(external.includes("OK")?')
            replace('let result=await externalLookup(state,names,signal);', "let result=state==='DC'?await dcBossLookup({apiBase,credentials,name,ein,aliases:names,signal,trace}):state==='OK'?await oklahomaLookup({apiBase,credentials,name,ein,aliases:names,signal,trace,onRecovery:options.onRecovery,postRun:options.postRun,documentRetryId:options.documentRetryId,searchPlan:options.okSearchPlan,finalStatusRetry:options.finalStatusRetry}):await externalLookup(state,names,signal);")
            replace("          record(result);", '''          if(state==='OK' && mode==='standard' && options.postRun!==true) {
            // Preserve the settled first response even if the user stops its retry.
            record(result);
            settledExternal.add(state);
            const originalOklahoma=result;
            result=await recoverOklahomaInRun({first:result,signal,trace,display:options.onRecovery,
              statusLabel:row=>window.CCIdentityReview.statusLabel(row),
              historyOnly:row=>window.CCIdentityReview.usesSearchHistoryOnly(row),
              lookup:(row,retrySignal,finalStatusRetry)=>oklahomaLookup({apiBase,credentials,name,ein,
                aliases:row.reviewed_alternate_names || names,signal:retrySignal,trace,postRun:true,
                documentRetryId:row.ok_document_retry_id,searchPlan:row.ok_search_plan,finalStatusRetry})});
            if(!signal?.aborted && results.get(state)===originalOklahoma)results.set(state,result);
          } else record(result);''')
            code=(ROOT/'deployment'/'ok-first-pass-ui.js').read_text(encoding='utf-8')+'\n'+(ROOT/'deployment'/'dc-boss-ui.js').read_text(encoding='utf-8')+'\n'+(ROOT/'deployment'/'ok-in-run-recovery.js').read_text(encoding='utf-8')
            replace('connector=Promise.all(dispatchOrder.map(async state=>{',
                    'const collectState=async state=>{')
            replace('      })).then(()=>{externalDone=true;});', '''      };
      const isolate = external.includes('OK') && dispatchOrder.length > 1 &&
        new URLSearchParams(location.search).get('ok_browser_order') === 'isolated';
      connector = (isolate ? collectOklahomaFirst(dispatchOrder, collectState, signal, trace)
        : Promise.all(dispatchOrder.map(collectState))).then(()=>{externalDone=true;});''')
            replace('  window.CCOptimized=Object.freeze({run,', code+"\n  window.CCOptimized=Object.freeze({dcBossLookup,dcBossMessage,oklahomaLookup,oklahomaMessage,run,")
    elif name == 'sales-mode.js':
        replace("const VERSION = '2026.09.29.1-sales';", "const VERSION = '2026.09."+TRIAL_RELEASE_LABEL+"-sales-trial';")
        replace('const NAMES = {', 'const NAMES = {"AL":"Alabama","NC":"North Carolina","NV":"Nevada","TN":"Tennessee",')
        # Staging has one check workflow. Keep only the existing display-status
        # formatter for the instant Sales report; do not mount the old mode UI.
        replace("  const main = document.querySelector('#appShell main');",
                "  window.CCSales=Object.freeze({version:VERSION,states:STATES,displayStatus});\n  return;\n  const main = document.querySelector('#appShell main');")
        replace('Choose any or all 34 states.', 'Choose any or all ${STATES.length} states.')
        replace('Select all 34</button>', 'Select all ${STATES.length}</button>')
        environment_label = 'Staging' if identity.get('permanent_staging') else 'Isolated Trial'
        replace('Staging · Sales Mode ${VERSION}', environment_label+' · Sales Mode ${VERSION}')
        replace('{signal:controller.signal}', '{signal:controller.signal,mode:"sales"}', 2)
    elif name == 'ny-connector.js':
        import re
        text = (ROOT/'deployment/nc-rate-limit-recovery.js').read_text(encoding='utf-8') + '\n' + text
        text = bind_il_replies(text)
        diagnostic_source = (Path(__file__).resolve().parents[1]/'browser-connector'/'protocol.js').read_text(encoding='utf-8')
        diagnostic_source = diagnostic_source.split('// BEGIN NY_DIAGNOSTICS:',1)[1].split('\n',1)[1].split('// END NY_DIAGNOSTICS',1)[0]
        text = diagnostic_source + '\n' + text
        text = text.replace('cc-ny-staging-v1', 'cc-final-four-trial-v1')
        # The worker owns FIFO within each registry. A page-wide promise tail
        # would serialize unrelated registries before they reach those lanes.
        replace('const pending = lookupTail.then(() => performLookup(input));', 'return performLookup(input);')
        replace('    lookupTail = pending.catch(() => {});', '')
        replace('    return pending;', '')
        replace('state: registryState = "NY", signal })', 'state: registryState = "NY", signal, mode = "standard", sales_cutoff_seconds })')
        replace('...(Array.isArray(alternate_names) ? {alternate_names} : {})', '...(mode==="sales" ? {alternate_names:[]} : (Array.isArray(alternate_names) ? {alternate_names} : {}))')
        replace('...(evidenceProtocol ? {evidence_protocol:evidenceProtocol}:{}),',
                '...(evidenceProtocol ? {evidence_protocol:evidenceProtocol}:{}),...(registryState==="NC" && mode==="standard" && connection.capabilities?.includes("nc-partial-originals-v1") ? {nc_partial_originals_protocol:"nc-partial-originals-v1"}:{}),')
        replace('{NY:"New York",IL:"Illinois",GA:"Georgia"}', '{NY:"New York",IL:"Illinois",GA:"Georgia",AL:"Alabama",NC:"North Carolina",NV:"Nevada",TN:"Tennessee",NM:"New Mexico",MS:"Mississippi"}')
        replace('    const supported = c =>', '    const finalFour = ["AL","NC","NV","TN","NM","MS"].includes(registryState);\n    const supported = c => (!finalFour || c.capabilities?.includes("final-four-public-v1")) &&')
        replace('mode = "standard", sales_cutoff_seconds })', 'mode = "standard", sales_cutoff_seconds, alertLease, extensionRefresh, onTennesseeAdmission, onTennesseeProgress })')
        replace('JSON.stringify({ ...credentials, ...fields })',
                'JSON.stringify({ ...credentials, ...fields, ...(alertLease ? {alert_lease:alertLease,alert_state:registryState} : {}), ...(extensionRefresh && registryState === "TN" ? {extension_refresh:extensionRefresh,extension_ein:ein.replace(/\\D/g,"")} : {}) })')
        replace('API + "/api/ny-connector"', 'API + (extensionRefresh && registryState === "TN" ? "/api/tn-extension-source" : alertLease ? "/api/alerts/runner/lookup" : finalFour ? "/api/final-four-connector" : "/api/ny-connector")')
        # These routes consume signed, stateless continuations. Replaying an
        # advance resends saved public evidence, never a browser search. Reuse
        # NY's existing one-attempt gateway recovery and original request signal.
        replace('if (registryState === "NY" && fields.action === "advance" && !cleanup',
                'if (["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) && fields.action === "advance" && !cleanup')
        replace('"New York: resubmitting the completed browser result once."',
                '`${label}: resubmitting the completed browser result once.`')
        replace('{state:"NY",stage:"master response retry",action:"advance",http_status:response.status}',
                '{state:registryState,stage:"master response retry",action:"advance",http_status:response.status}')
        replace('headers: { "Content-Type": "application/json" }', 'headers: { "Content-Type": "application/json", "Authorization": "Bearer " + admin_passcode }')
        replace('action: "start", state: registryState,', 'action: "start", mode, ...(finalFour && sales_cutoff_seconds!==undefined ? {sales_cutoff_seconds}:{}), state: registryState,')
        replace('recovery_protocol: "il-fresh-page-v1"', 'recovery_protocol: registryState === "AL" ? "al-unread-image-v1" : registryState === "NC" ? "nc-fresh-search-v1" : registryState === "TN" && mode==="standard" && !alertLease && !extensionRefresh && ["/","/instant-compliance-snapshot","/instant-compliance-snapshot/"].includes(location.pathname) && new URLSearchParams(location.search).get("aurora_connector_test")!=="popup" ? (connection.capabilities?.includes("tn-co-detail-v1") ? "tn-co-detail-v1" : "tn-reviewed-detail-v1") : "il-fresh-page-v1"')
        replace('registryState !== "IL" || recoveryUsed', '(!["IL", "NC", "AL", "MS"].includes(registryState) && !(registryState==="TN" && state.recovery.reason==="NY_CONNECTOR_REGISTRY_TN_DETAIL_RESPONSE_PENDING" && state.query?.operation==="search")) || recoveryUsed')
        replace('onProgress?.("Illinois: verification stalled. Reopening the state page once and resuming this check.");',
                'if(state.recovery.reason!=="NY_CONNECTOR_NC_RATE_LIMITED")onProgress?.(`${label}: the search stalled. Reopening the state page once and resuming this check.`);')
        replace('          lookupId = crypto.randomUUID().replaceAll("-", "");',
                '          await waitNcRateLimitRecovery(state,registryState,signal,lookupDeadline,onProgress);\n          lookupId = crypto.randomUUID().replaceAll("-", "");')
        replace('() => onProgress?.("Illinois: waiting to resume after verification recovery."), "IL", recoverySignal',
                '() => onProgress?.(`${label}: waiting to resume this check.`), registryState, recoverySignal')
        # One active Nevada budget spans startup, every name and worker retries.
        # Enforce it on Aurora/Alerts' page, not a throttled registry-page timer.
        replace('      let lookupDeadline = Date.now() + Math.min(300000, Number.isFinite(state.lookup_remaining_ms) ? Math.max(0,state.lookup_remaining_ms) : 300000);',
                '      let lookupDeadline = Date.now() + Math.min(registryState === "NV" ? 180000 : 300000, Number.isFinite(state.lookup_remaining_ms) ? Math.max(0,state.lookup_remaining_ms) : 300000);')
        replace('reason: "NY_CONNECTOR_TIMEOUT" });\n          break;',
                'reason: registryState === "NV" ? "NY_CONNECTOR_REGISTRY_NV_LOOKUP_TIMEOUT" : "NY_CONNECTOR_TIMEOUT" });\n          break;')
        replace('completed = {ok:false,reason:"NY_CONNECTOR_TIMEOUT"};',
                'completed = {ok:false,reason:registryState === "NV" ? "NY_CONNECTOR_REGISTRY_NV_LOOKUP_TIMEOUT" : "NY_CONNECTOR_TIMEOUT"};')
        replace('const searchSignal = recoveryUsed ?', 'const searchSignal = (recoveryUsed || finalFour) ?')
        replace('if (!recoveryUsed) throw error;', 'if (!recoveryUsed && !finalFour) throw error;')
        # Trial-only, public-stage diagnostics. Never emit credentials, signed
        # continuations, source pages, or verification challenge material.
        replace('    async function api(fields, cleanup = false) {', '''    const trace = (stage, query = null, detail = {}) => {
      const publicQuery = query ? Object.fromEntries(Object.entries(query).filter(([key]) => ["state","operation","name","identifier","ein","orgName","orgID","city"].includes(key))) : null;
      onProgress?.(`${label}: ${stage}.`, {state:registryState,stage,lookup_id:lookupId||null,query:publicQuery,...detail});
    };
    async function api(fields, cleanup = false) {
      if (!cleanup) trace("master request", null, {action:fields.action});''')
        replace('      let connection = await bridge("ping", null, null, null, ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) ? registryState : null, signal);',
                '      trace("connector handshake started");\n      let connection = await bridge("ping", null, null, null, ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) ? registryState : null, signal);')
        replace('      let acquired = connection;',
                '      trace("connector handshake returned",null,{ok:connection.ok===true,reason:connection.reason||""});\n      let acquired = connection;')
        replace('        acquired = await bridge("acquire", null, lookupId,',
                '        trace("connector queue entered");\n        acquired = await bridge("acquire", null, lookupId,', 2)
        replace('      // Start the signed continuation only after queue admission.',
                '      if(registryState==="TN" && acquired.ok)onTennesseeAdmission?.();\n      trace("connector queue returned",null,{ok:acquired.ok===true,reason:acquired.reason||""});\n      // Start the signed continuation only after queue admission.')
        replace('          if (!recoveryUsed && !finalFour) throw error;',
                '          trace("browser query exception",state.query,{name:error?.name||"Error",reason:error?.message||""});\n          if (!recoveryUsed && !finalFour) throw error;')
        replace('      return payload;', '      if(registryState==="TN" && fields.action==="advance" && fields.evidence?.complete===true && fields.evidence.query?.operation==="search" && typeof fields.evidence.query.name==="string" && ["search","complete"].includes(payload.phase))onTennesseeProgress?.(fields.evidence.query.name);\n      return payload;')
        replace('      const payload = await response.json();', '      const payload = await response.json();\n      if (!cleanup) trace("master response", null, {action:fields.action,http_status:response.status,phase:payload.phase,diagnostic:payload.result?.lab_diagnostic||null});')
        replace('        let completed;', '''        const nvFollowup = registryState === "NV" && state.query?.operation === "detail"
          && Number.isInteger(state.nv_followup_ms) && state.nv_followup_ms >= 0 && state.nv_followup_ms <= 45000
          ? state.nv_followup_ms : null;
        const nvTimeout = nvFollowup !== null && nvFollowup < lookupDeadline - Date.now()
          ? AbortSignal.timeout(nvFollowup) : null;
        const ncOriginalsDeadline=registryState==="NC" && state.nc_partial_originals?.schema===1
          && Number.isFinite(state.nc_partial_originals.deadline) ? state.nc_partial_originals.deadline*1000 : null;
        const ncOriginalsTimeout=ncOriginalsDeadline!==null
          ? AbortSignal.timeout(Math.max(1,Math.min(30000,ncOriginalsDeadline-Date.now(),lookupDeadline-Date.now()))) : null;
        let completed;
        trace("browser query started", state.query);''')
        replace('          const searchSignal = (recoveryUsed || finalFour) ? AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(Math.max(1, lookupDeadline-Date.now()))]) : signal;',
                '          const searchSignal = (recoveryUsed || finalFour) ? AbortSignal.any([...(signal ? [signal] : []), ...(nvTimeout ? [nvTimeout] : []), ...(ncOriginalsTimeout ? [ncOriginalsTimeout] : []), AbortSignal.timeout(Math.max(1, lookupDeadline-Date.now()))]) : signal;')
        replace('          completed = await bridge("search",', '''          if (nvFollowup === 0) {
            completed = {ok:false,reason:"NY_CONNECTOR_NV_FOLLOWUP_TIMEOUT"};
          } else completed = await bridge("search",''')
        replace('completed = {ok:false,reason:registryState === "NV" ? "NY_CONNECTOR_REGISTRY_NV_LOOKUP_TIMEOUT" : "NY_CONNECTOR_TIMEOUT"};',
                'completed = {ok:false,reason:nvTimeout?.aborted ? "NY_CONNECTOR_NV_FOLLOWUP_TIMEOUT" : registryState === "NV" ? "NY_CONNECTOR_REGISTRY_NV_LOOKUP_TIMEOUT" : "NY_CONNECTOR_TIMEOUT"};')
        replace('progress => onProgress?.(progress.reconnecting ? `${label}: reconnecting and resuming this check.',
                'progress => ["opening_page","waiting_for_form","preparing_query","query_sent"].includes(progress.ny_phase) ? trace("browser stage", state.query, {ny_phase:progress.ny_phase}) : Array.isArray(progress.ny_diagnostics) ? trace("browser stage", state.query, {ny_diagnostics:nyDiagnostics(progress.ny_diagnostics)}) : onProgress?.(progress.reconnecting ? `${label}: reconnecting and resuming this check.')
        replace('        state = completed.ok', '        trace("browser query returned", state.query, {ok:completed.ok,reason:completed.reason||"",query_id:state.query_id||null,workflow_observation:completed.workflow_observation||null,workflow_delivery:completed.workflow_delivery||null,...(registryState==="NY" ? {ny_diagnostics:nyDiagnostics(completed.ny_diagnostics)} : {}),...(["GA","MS","NC","TN","AL","IL","NM","NV","NY","ND"].includes(registryState) && Array.isArray(completed.trial_diagnostics) ? {trial_diagnostics:completed.trial_diagnostics} : {}),...(["NY_CONNECTOR_VERIFICATION_REJECTED","NY_CONNECTOR_SEARCH_VERIFICATION_REJECTED"].includes(completed.ny_failure_cause) ? {ny_failure_cause:completed.ny_failure_cause,ny_reset_cooldown:completed.ny_reset_cooldown===true} : {}),...(completed.nv_readiness ? {nv_readiness:completed.nv_readiness} : {}),...(completed.nc_submission ? {nc_submission:completed.nc_submission} : {}),...(["visible","hidden"].includes(completed.page_visibility) ? {page_visibility:completed.page_visibility} : {}),...(registryState === "IL" && Array.isArray(completed.diagnostics) ? {il_dom:completed.diagnostics.slice(0,32).map(({phase,event,elapsed_ms,visibility})=>({phase,event,elapsed_ms,visibility}))} : {}),...(registryState === "NV" && completed.evidence?.filings ? {nv_filings:{complete:completed.evidence.filings.complete===true,total:completed.evidence.filings.total??null,failure_code:completed.evidence.filings.failure_code||""}} : {})});\n        state = completed.ok')
        replace('reason: completed.reason });', 'reason: completed.reason, ...(registryState==="NC" && completed.reason==="NY_CONNECTOR_REGISTRY_NC_RESULT_COUNT_MISMATCH" && completed.nc_partial_candidates ? {nc_partial_candidates:completed.nc_partial_candidates} : {}) });')
        # Older loaded workers can still return a generic readiness timeout.
        # Use their observed Nevada form state, never the timeout alone.
        replace('        state = completed.ok', '''        const nvForm = completed.nv_readiness;
        if (registryState === "NV" && state.query?.operation === "search" &&
            completed.ok === false && completed.reason === "NY_CONNECTOR_TAB_READY_TIMEOUT" &&
            nvForm?.document_loaded === true && nvForm.search_route === true &&
            (nvForm.loader_clear === false || nvForm.inputs_present === false) &&
            nvForm.handoff?.search_complete === false && nvForm.handoff.command_matches_reply === true) {
          completed = {...completed, reason:"NY_CONNECTOR_REGISTRY_NV_FORM_LOAD_TIMEOUT"};
        }
        state = completed.ok''')
        # An explicit source rejection is not an idle browser form. The
        # installed collector already exports these bounded public timings.
        # Keep its normal same-page attempt, but do not amplify a 429 by
        # requesting the master's fresh-page recovery as well.
        replace('        state = completed.ok', '''        if (registryState === "NC" && completed.ok === false &&
            completed.reason === "NY_CONNECTOR_NC_SEARCH_NOT_STARTED" &&
            Array.isArray(completed.nc_submission) && completed.nc_submission.some(entry =>
              Array.isArray(entry?.requests) && entry.requests.some(request =>
                request?.search_route === true && request.status === 429))) {
          completed = {...completed, reason:"NY_CONNECTOR_NC_RATE_LIMITED"};
        }
        state = completed.ok''')
        # Use exactly the same compatibility predicate at run admission and
        # lookup admission; leave the signed state workflow and queue alone.
        support = re.search(r'(?m)^    const supported = c => ([^\r\n]+);', text)
        if not support:
            raise RuntimeError("Missing registry connector capability predicate")
        support_test = support[1].replace('!finalFour', '!["AL","NC","NV","TN","NM","MS"].includes(registryState)')
        replace(support[0], '    const supported = c => supportsRegistry(c, registryState);')
        replace('  async function setup() {', '''  const supportsRegistry = (c, registryState) => ''' + support_test + ''';
  let firststopAvailable = false;
  let foregroundHolders = 0;
  let admissionTail = Promise.resolve();
  function serializeAdmission(action) {
    const next = admissionTail.then(action);
    admissionTail = next.catch(() => {});
    return next;
  }
  async function preflight(states) {
    const response = await connectorReadiness();
    firststopAvailable = response?.ok === true && response.capabilities?.includes('nd-firststop-v1') === true;
    if (!response.ok || !response.capabilities?.includes("aurora-alerts-exclusive-v1") || !response.capabilities?.includes("ein-light-name-20s-v1") || !states.every(state => supportsRegistry(response, state)))
      return {ok:false, reason:response.ok ? "NY_CONNECTOR_UPDATE_REQUIRED" : "NY_CONNECTOR_UNAVAILABLE"};
    return serializeAdmission(async () => {
      if (foregroundHolders) { foregroundHolders++; return {ok:true}; }
      const admitted = await bridge("foreground-start");
      if (admitted.ok) foregroundHolders = 1;
      return admitted;
    });
  }
  function release() {
    return serializeAdmission(() => {
      if (foregroundHolders <= 0 || --foregroundHolders > 0) return {ok:true};
      return bridge("foreground-end");
    });
  }
  async function setup() {''')
        replace('action === "ping" ? 5000', '["ping","foreground-start","foreground-end"].includes(action) ? 5000')
        replace('Object.freeze({ setup, lookup, refresh })', 'Object.freeze({ setup, lookup, refresh, preflight, release, firststopReady:()=>firststopAvailable })')
    if name == 'index.html' and os.environ.get('CE_PERMANENT_STAGING') == '1':
        # Install only on the Standard results page after the main connector lease is released.
        recovery = (ROOT/'deployment/post-run-recovery.js').read_text(encoding='utf-8')
        replace('    let latestResults = [];', recovery + '''
    let latestResults = [];
    let recoveryRunId = null;
    let pendingRecoveryExport;
    const postRunRecovery = createPostRunRecovery({
      contains:row => latestResults.includes(row),
      rowBusy:(result, busy) => updateRecoveryRow(resultRows.rows[latestResults.indexOf(result)], result, busy),
      historyOnly:row => window.CCIdentityReview.usesSearchHistoryOnly(row),
      statusLabel:row => window.CCIdentityReview.statusLabel(row),
      commit:(row, updated) => renderResults(latestResults.map(item => item === row ? updated : item), true),
      observe:event => (window.__CCLabStateTrace ||= []).push({at:Date.now(), stage:'post-run recovery', ...event}),
      display:message => {
        let note = document.getElementById('postRunRecoveryStatus');
        if (!message) { note?.remove(); return; }
        if (!note) {
          note=document.createElement('p'); note.id='postRunRecoveryStatus'; note.setAttribute('role','status');
          document.getElementById('resultElapsed').after(note);
        }
        note.textContent=message;
      },
      lookup:async (row, context, signal, finalStatusRetry) => {
        signal.throwIfAborted();
        if (email.value.trim() !== context.email || !internalUnlocked) throw Error('Session changed');
        return withStateConnector(row, () => {
          signal.throwIfAborted();
          return requestSingleState(API_BASE, row.ein, context.email, row.state, row.organization_name,
            true, row.reviewed_alternate_names || context.aliases, {signal,postRun:true,finalStatusRetry,documentRetryId:row.ok_document_retry_id,okSearchPlan:row.ok_search_plan});
        });
      }
    });
    function updateRecoveryRow(row, result, busy) {
      if (!row) return;
      const button = row.querySelector('[data-state-retry]');
      const label = stateCheckboxes.find(box => box.value === result.state)?.closest('label')?.textContent.trim() || result.state;
      if (button) {
        if (busy && !button.dataset.retryLabel) {
          button.dataset.retryLabel = button.textContent;
          button.textContent = 'Retrying ' + label + '…';
          button.disabled = true;
        } else if (!busy && button.dataset.retryLabel) {
          button.textContent = button.dataset.retryLabel;
          delete button.dataset.retryLabel;
          button.disabled = false;
        }
      } else if (busy && !row.querySelector('[data-recovery-note]')) {
        const note = document.createElement('p');
        note.dataset.recoveryNote = 'true';
        note.setAttribute('role', 'status');
        note.textContent = 'Recovering evidence for ' + label + '…';
        row.lastElementChild.append(note);
      } else if (!busy) row.querySelector('[data-recovery-note]')?.remove();
    }''')
        replace('ein:original.ein, credentials:{email:email.value.trim()',
                'ein:original.ein, aliases:original.reviewed_alternate_names || runAlternateNames, '
                'searchPlan:original.ok_search_plan, credentials:{email:email.value.trim()')
        replace('command => useOklahomaFiling(result, command));', '''command => useOklahomaFiling(result, command));
        if (postRunRecovery.isRetrying(result)) updateRecoveryRow(row, result, true);''')
        replace('      return foregroundResultAction(original, () => retryStateResultOwned(original));', '''      if (postRunRecovery.isRetrying(original)) return;
      return postRunRecovery.retryRow(original, () => withStateConnector(original, () => retryStateResultOwned(original)));''')
        replace('      return foregroundResultAction(original, () => reviewIdentityOwned(original, candidateId, action));',
                '      return postRunRecovery.reviewRow(original, action, () => withStateConnector(original, () => reviewIdentityOwned(original, candidateId, action)));')
        replace('    async function foregroundResultAction(original, action) {',
                '    async function withStateConnector(original, action) {')
        replace('        connectorPreflightPending = true;', '        connectorPreflightPending = true;\n        await postRunRecovery.stop("new run starting");')
        # A requested export should contain all recovered rows, even when the
        # user clicks between the main results and the last evidence commit.
        export_guard = '''      const recovery = pendingRecoveryExport || postRunRecovery.whenSettled();
      if (recovery) {
        const check = recoveryRunId;
        reportMessage.textContent = "Finishing state retries before preparing your download…";
        await recovery;
        if (recoveryRunId !== check || runController || connectorPreflightPending) return;
      }'''
        replace('    function downloadExcel() {', '    async function downloadExcel() {\n' + export_guard)
        replace('    async function generateReport(packageMode = false) {',
                '    async function generateReport(packageMode = false) {\n' + export_guard)
        replace('      const completedCheckId = crypto.randomUUID();', '      let postRunRows, releaseRecoveryExport;\n      const completedCheckId = crypto.randomUUID();\n      recoveryRunId = completedCheckId;')
        replace('            ? `Stopped after ${completed} of ${total} states.` :',
                '            ? `Stopped after ${completed} of ${total} states. Automatic retries are stopped. Use Retry beside a completed state to retry it.` :')
        replace('          onResult:()=>{completed++;', '''          onRecovery:message=>{document.getElementById('progressLabel').textContent=message || 'Checking public registry…';},
          onResult:()=>{completed++;''')
        replace('        renderResults(results);', '''        renderResults(results);
        if (internalUnlocked && results.length === states.length && new Set(results.map(r => r.state)).size === states.length
            && results.every(r => states.includes(r.state))) {
          postRunRows = results;
          pendingRecoveryExport = new Promise(resolve => { releaseRecoveryExport = resolve; });
        }''')
        replace('        runController = null;', '''        runController = null;
        if (postRunRows) {
          const recovery = !connectorPreflightPending && recoveryRunId === completedCheckId
            ? postRunRecovery.start(postRunRows.filter(row => latestResults.includes(row)), {email:emailValue, aliases:[...runAlternateNames]}) : undefined;
          pendingRecoveryExport = undefined;
          releaseRecoveryExport(recovery);
        }''')
        replace('alternateNames = runAlternateNames, {signal,mode="standard",onTennesseeAdmission,onTennesseeProgress} = {}',
                'alternateNames = runAlternateNames, {signal,mode="standard",onTennesseeAdmission,onTennesseeProgress,postRun=false,finalStatusRetry=false,documentRetryId,okSearchPlan} = {}')
        replace('original.organization_name, true, original.reviewed_alternate_names || []);',
                'original.organization_name, true, original.reviewed_alternate_names || (original.state === "OK" ? runAlternateNames : []), '
                'original.state === "OK" ? {postRun:true,documentRetryId:original.ok_document_retry_id,okSearchPlan:original.ok_search_plan} : {});')
        replace('states:[state], aliases:alternateNames, credentials:', 'states:[state], aliases:alternateNames, postRun, finalStatusRetry, documentRetryId, okSearchPlan, credentials:')
    return insight_asset(name, text)


def insight_asset(name, text):
    """Trial-only Head Start/report integration; protected frontend stays frozen."""
    if not trial_identity() or name != 'index.html':
        return text
    text = text.replace('\r\n', '\n')
    replacements = [
        ('>Generate report</button>', '>Connect to Insight</button>'),
        ('    const STAGING_ACCESS_REQUIRED = true;', '    const STAGING_ACCESS_REQUIRED = true;\n    window.CCHeadStartConfig = () => ({apiBase:API_BASE,email:email.value.trim(),passcode:adminPasscode.value.trim(),unlocked:internalUnlocked,generateReport,renderResults});'),
        ('      unlockButton.textContent = internalUnlocked ? "Unlocked" : "Unlock";', '      unlockButton.textContent = internalUnlocked ? "Unlocked" : "Unlock";\n      window.CCHeadStart?.applyStates();'),
        ('      resultPanel.classList.remove("hidden");', '      resultPanel.classList.remove("hidden");\n      window.CCHeadStart?.refresh();'),
        ('      generateReportButton.classList.toggle("hidden", !results.length);', '      generateReportButton.classList.toggle("hidden", !results.length || !window.CCHeadStart?.hasAssessment());\n      window.dispatchEvent(new CustomEvent("cc-standard-results", { detail: { results } }));'),
        ('const reportFields = ["organization_name",', 'const reportFields = ["success", "error", "organization_name",'),
        ('        const response = await fetch(`${API_BASE}/api/report`, {', '        const assessment = packageMode ? null : window.CCHeadStart?.forResults(results);\n        if (!packageMode) window.CCHeadStart?.save().catch(() => {});\n        const response = await fetch(`${API_BASE}/api/report`, {'),
        ('headers: { "Content-Type": "application/json" },\n          signal: controller.signal,', 'headers: { "Content-Type": "application/json", "Authorization": "Bearer " + adminPasscode.value.trim() },\n          signal: controller.signal,'),
        ('body: JSON.stringify({ results, ...(packageMode ? {package: true} : {}), email: email.value.trim(), admin_passcode: adminPasscode.value.trim() })', 'body: JSON.stringify({ results, ...(packageMode ? {package: true} : {head_start:assessment}), email: email.value.trim(), admin_passcode: adminPasscode.value.trim() })'),
        ('`CharityClarity Aurora-', "`CharityClarity ${window.CCHeadStart?.forResults(results)?'Insight':'Aurora'}-"),
        ('generateReportButton.disabled = submitButton.disabled || !latestResults.length;', 'generateReportButton.disabled = !latestResults.length || !window.CCHeadStart?.hasAssessment();'),
        ('      stateCheckboxes.forEach((box) => { box.checked = false; });\n\n      updatePasscodeVisibility();', '      if(!window.CCHeadStart?.hasAssessment())stateCheckboxes.forEach((box) => { box.checked = false; });\n\n      updatePasscodeVisibility();'),
        ('</head>', '  <link rel="stylesheet" href="/head-start/journey.css?v=20261109.1">\n</head>'),
        ('</body>', '  <script src="/head-start-bridge.js?v=2.0.8"></script>\n  <script src="/sales-extract.js?v=3"></script>\n</body>'),
    ]
    for old, new in replacements:
        if text.count(old) != 1:
            raise RuntimeError('Insight frontend template mismatch: '+old[:100]+'; matches='+str(text.count(old)))
        text = text.replace(old, new, 1)
    return text



def shared_readiness_asset(text):
    """Share an in-flight read-only ping; preserve every state lookup owner."""
    old = '      let connection = await bridge("ping", null, null, null, ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) ? registryState : null, signal);\r\n      // A sleeping/busy extension can miss one readiness response. Retry only\r\n      // this read-only handshake once, before acquiring or starting any check.\r\n      if (!connection.ok && connection.reason === "NY_CONNECTOR_UNAVAILABLE") {\r\n        connection = await bridge("ping", null, null, null, ["NY","IL","GA","AL","NC","NV","TN","NM","MS"].includes(registryState) ? registryState : null, signal);\r\n      }\r\n'
    replacement = '      let connection = await connectorReadiness(signal);\n'
    helper = '  // Only the read-only connection check is shared. Never cache a settled\n  // reply or share registry requests, lookup IDs, owner bindings or decisions.\n  let pendingReadiness = null;\n  function connectorReadiness(signal) {\n    signal?.throwIfAborted();\n    if (!pendingReadiness) {\n      const pending = (async () => {\n        let response = await bridge("ping", null, null, null, "NY");\n        if (!response.ok && response.reason === "NY_CONNECTOR_UNAVAILABLE")\n          response = await bridge("ping", null, null, null, "NY");\n        return response;\n      })();\n      pendingReadiness = pending;\n      const clear = () => { if (pendingReadiness === pending) pendingReadiness = null; };\n      pending.then(clear, clear);\n    }\n    const pending = pendingReadiness;\n    if (!signal) return pending;\n    // A cancelled state stops waiting without cancelling other consumers.\n    // The read-only operation itself remains bounded by the existing 2x5s cap.\n    return new Promise((resolve, reject) => {\n      const abort = () => { signal.removeEventListener(\'abort\', abort); reject(signal.reason); };\n      signal.addEventListener(\'abort\', abort, {once:true});\n      pending.then(value => { signal.removeEventListener(\'abort\', abort); resolve(value); },\n        error => { signal.removeEventListener(\'abort\', abort); reject(error); });\n    });\n  }\n'
    if text.count(old) != 1:
        old = old.replace('\r\n', '\n')
    anchor = '  const supportsRegistry ='
    if text.count(old) != 1 or text.count(anchor) != 1:
        raise RuntimeError('Shared readiness frontend contract mismatch')
    return text.replace(old, replacement, 1).replace(anchor, helper + anchor, 1)


def staging_collector_entry(path):
    """Restore the existing interactive registry rail on normal staging entry."""
    entry = urlparse(path)
    if entry.netloc or entry.scheme or entry.path not in {
            '/', '/instant-compliance-snapshot', '/instant-compliance-snapshot/',
            '/registry-snapshot', '/registry-snapshot/'}:
        return None
    layouts = [value for key, value in parse_qsl(entry.query, keep_blank_values=True)
               if key == 'collector_layout']
    if layouts:
        if entry.path != '/' and layouts == ['duo']:
            return urlunparse(('', '', '/', '', entry.query, ''))
        return None
    query = entry.query + '&collector_layout=duo' if entry.query else 'collector_layout=duo'
    return urlunparse(('', '', '/', '', query, ''))


def alerts_navigation(data, anchor, *, aurora=False):
    if os.environ.get('CE_PERMANENT_STAGING') != '1' or not trial_identity():
        return data
    link = ('<a href="/alerts/" class="cc-alert-button" data-cc-alerts-link>CharityClarity Alerts '
            '<span class="cc-alert-count" aria-hidden="true" hidden></span></a>')
    if aurora:
        link = ('<nav id="ccProductButtons" class="cc-product-buttons" aria-label="CharityClarity products">'
                '<a href="/alerts/" target="_blank" rel="opener" class="cc-journey-cta cc-alert-cta" data-cc-alerts-link aria-label="CharityClarity Alerts">'
                '<span class="cc-journey-mark cc-journey-mark--signature" aria-hidden="true">'
                '<img src="/head-start/charityclarity-wordmark.png" alt="">'
                '<span class="cc-journey-script">Alerts</span></span>'
                '<span class="cc-alert-count" aria-hidden="true" hidden></span></a></nav>')
    return (data.replace(anchor, link+anchor, 1)
                .replace('</head>', '<link rel="stylesheet" href="/alerts.css?v=20261109.3"></head>', 1)
                .replace('</body>', '<script src="/alerts.js?v=20261109.1" defer></script></body>', 1))


def lab_asset(path):
    entry = urlparse(path)
    path = unquote(entry.path)
    if path.startswith('/assets/pdfjs/'):
        root=(ROOT/'web-staging/assets/pdfjs').resolve()
        file=(root/path.removeprefix('/assets/pdfjs/')).resolve()
        types={'.mjs':'text/javascript','.js':'text/javascript','.wasm':'application/wasm','.bcmap':'application/octet-stream','.ttf':'font/ttf','.pfb':'application/octet-stream'}
        if not file.is_relative_to(root) or file.suffix.lower() not in types or not file.is_file():return None
        return file.read_bytes(),types[file.suffix.lower()]
    if path in ('/alerts','/alerts/','/alerts.html','/alerts.js','/alerts.css','/alerts-runner.html','/alerts-runner.js','/alerts-browser.js'):
        if os.environ.get('CE_PERMANENT_STAGING') != '1' or not trial_identity():
            return None
        file = ROOT/'web-staging'/('alerts.html' if path in ('/alerts','/alerts/') else path.lstrip('/'))
        return file.read_bytes(), mimetypes.guess_type(file)[0]
    if path in ('/head-start', '/head-start/'):
        path = '/head-start/index.html'
    if path.startswith('/head-start/') or path in ('/head-start-bridge.js', '/sales-extract.js'):
        root = (ROOT/'deployment/insight').resolve()
        file = (root/path.lstrip('/')).resolve()
        if (not file.is_relative_to(root) or file.suffix.lower() not in {'.html','.js','.css','.png','.svg','.ttf'} or not file.is_file()):
            return None
        data=file.read_bytes()
        if path=='/head-start/index.html':
            data=alerts_navigation(data.decode(),'<button class="textbtn" id="sourcesBtn">').encode()
        return data, mimetypes.guess_type(file)[0] or 'application/octet-stream'
    if path == '/connector/final-four-validation.html' and trial_identity():
        return (ROOT/'deployment/final-four-validation.html').read_bytes(), 'text/html'
    if path in ('/', '/registry-snapshot', '/registry-snapshot/', '/instant-compliance-snapshot', '/instant-compliance-snapshot/'):
        path = '/index.html'
    root = (ROOT / 'web-staging').resolve()
    file = (root / path.lstrip('/')).resolve()
    if not file.is_relative_to(root) or file.suffix.lower() not in {'.html', '.js', '.css', '.png', '.ico', '.svg', '.jpg'}:
        return None
    if not file.is_file():
        return None
    data = file.read_bytes()
    if file.suffix.lower() in {'.html', '.js', '.css'}:
        text = data.decode('utf-8')
        text = final_four_asset(file.name, text)
        if file.name == "ny-connector.js" and trial_identity():
            text = shared_readiness_asset(text)
            # ND can use the signed browser continuation from the state retry button.
            text = (text.replace('"NM","MS"]', '"NM","MS","ND"]')
                    .replace("'NM','MS']", "'NM','MS','ND']")
                    .replace('MS:"Mississippi"}', 'MS:"Mississippi",ND:"North Dakota"}')
                    .replace('const supportsRegistry = (c, registryState) => ',
                             'const supportsRegistry = (c, registryState) => (registryState !== "ND" || c?.capabilities?.includes("nd-firststop-v1")) && '))

        for origin in ('https://instant-compliance-snapshot-api-staging-8dnk.onrender.com',
                       'https://instant-compliance-snapshot-api-staging.onrender.com',
                       'https://staging.compliance-express.com'):
            text = text.replace(origin, LAB_ORIGIN)
        if file.name == 'index.html':
            text=alerts_navigation(text,'<!-- Aurora product navigation -->',aurora=True)
            if (os.environ.get('CE_PERMANENT_STAGING') == '1' and entry.path in {'/', '/instant-compliance-snapshot', '/instant-compliance-snapshot/'}
                    and dict(parse_qsl(entry.query, keep_blank_values=True)).get('aurora_connector_test') != 'popup'):
                # The installed connector still supplies the optional duo layout.
                # Drop its presentation stylesheet while retaining collector routing.
                text = text.replace('</head>', """<script id="cc-quiet-aurora-layout">
(() => {
  const removeCollectorLayout = () => {
    const layout = document.getElementById('cc-two-window-trial-style');
    if (!layout) return false;
    layout.remove();
    return true;
  };
  if (removeCollectorLayout()) return;
  const observer = new MutationObserver(() => {
    if (removeCollectorLayout()) observer.disconnect();
  });
  observer.observe(document.documentElement, {childList: true, subtree: true});
  window.addEventListener('load', () => observer.disconnect(), {once: true});
})();
</script></head>""", 1)
            title = 'CharityClarity Staging — ' if os.environ.get('CE_PERMANENT_STAGING') == '1' else 'Performance Lab — '
            text = text.replace('<title>', '<title>'+title, 1)
            text = text.replace('<body', '<body data-performance-lab="true"', 1)
            ny_note = ('New York uses this lab\'s isolated browser connector.' if trial_identity() else
                       'New York uses an isolated backend browser.' if os.environ.get('CE_LAB_NY_BROWSER') == '1' else
                       'New York browser validation is not enabled.')
            marker = ('<div style="padding:10px;background:#fff3cd;color:#533f03;text-align:center">'
                      + ('CharityClarity staging. ' if os.environ.get('CE_PERMANENT_STAGING') == '1'
                         else 'Isolated performance lab. Capacity is under evaluation. ')
                      + ny_note+'</div>')
            import re
            text = re.sub(r'(<body\b[^>]*>)', lambda m: m.group(1) + marker, text, count=1)
        data = text.encode('utf-8')
    return data, mimetypes.guess_type(file)[0] or 'application/octet-stream'


def build_handler(master, key, capacity=None, durable=None, alerts=None):
    if durable is not None:
        from deployment import state_snapshots
        state_snapshots.STORE = state_snapshots.PostgresStore(
            durable.pool,provisional_enabled=os.environ.get('CE_PERMANENT_STAGING')=='1')
    staging = trial_identity() if os.environ.get('CE_PERMANENT_STAGING') == '1' else None
    browser_sign_in = bool(staging and staging.get('permanent_staging'))
    lock = threading.Lock()
    telemetry = {'started_epoch': time.time(), 'active_requests': 0, 'peak_requests': 0, 'completed_requests': 0}

    class LabHandler(master.RegistrySnapshotHandler):
        def _send_json(self, status_code, payload, extra_headers=None):
            from deployment.lab_capacity import REQUEST_TIMING
            if (os.environ.get('CE_PERMANENT_STAGING')=='1' and self.path=='/api/final-four-connector'
                    and status_code==200 and isinstance(payload,dict) and payload.get('phase')=='complete'
                    and isinstance(payload.get('result'),dict) and payload['result'].get('state')=='TN'):
                from deployment.tn_extension_refresh import issue_public_proof
                try:proof=issue_public_proof(master,self,payload['result'],time.time())
                except Exception:proof=''  # Optional metadata must never block the main result.
                if proof:payload={**payload,'result':{**payload['result'],'extension_source_token':proof}}
            timing = REQUEST_TIMING.get()
            headers = dict(extra_headers or {})
            if timing is not None:
                queue = timing.get('queue_seconds', 0)
                elapsed = time.monotonic() - timing['started']
                headers['Server-Timing'] = f'queue;dur={queue*1000:.2f}, execution;dur={max(0, elapsed-queue)*1000:.2f}'
                headers['X-CC-Lab-Version'] = master.APP_VERSION
            return super()._send_json(status_code, payload, headers)

        def authorized(self):
            if valid_authorization(self.headers.get('Authorization', ''), key):
                return True
            if browser_sign_in and staging_browser_sign_in.valid_aurora_post(self, key, LAB_ORIGIN):
                return True
            if getattr(self, 'command', '') == 'POST':
                # Closing with unread request bytes can reset the connection
                # before the caller receives the denial. Drain only a small,
                # bounded body, with a separate one-second rejection deadline.
                self.close_connection = True
                previous_timeout = self.connection.gettimeout()
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if 0 < length <= 32768:
                        deadline = time.monotonic()+1
                        while length and (remaining := deadline-time.monotonic()) > 0:
                            self.connection.settimeout(remaining)
                            chunk = self.rfile.read1(length)
                            if not chunk: break
                            length -= len(chunk)
                except (OSError, ValueError):
                    pass
                finally:
                    self.connection.settimeout(previous_timeout)
            if (browser_sign_in and self.command == 'POST' and self.path.startswith('/api/')
                    and self.headers.get('Origin') == LAB_ORIGIN
                    and self.headers.get('Sec-Fetch-Site') == 'same-origin'):
                self._send_json(403, {'error': 'Staging sign-in required.'},
                                {'Cache-Control': 'no-store', 'X-CC-Staging-Access': 'required'})
                return False
            self._send_json(401, {'error': 'Private performance lab access required.'},
                            {'WWW-Authenticate': 'Basic realm="CharityClarity performance lab"', 'Cache-Control': 'no-store'})
            return False

        def _send_healthz(self, include_body=True):
            data = {'ok': True, 'app_version': master.APP_VERSION,
                    'environment': 'staging' if os.environ.get('CE_PERMANENT_STAGING') == '1' else 'performance-lab',
                    'supported_states': master.SUPPORTED_STATES, 'private_access': True,
                    'ny_browser_validation_enabled': os.environ.get('CE_LAB_NY_BROWSER') == '1', 'shared_helpers_enabled': False,
                    'durable_workflows_enabled': durable is not None,
                    'sales_queue_policy': getattr(durable, 'sales_policy', None),
                    'downloadable_data': {s: master.downloadable_data_info(s) for s in ('KS','KY','LA','NH','OR')}}
            if os.environ.get('CE_FINAL_FOUR_TRIAL') == '1':
                data['trial_access_active'] = trial_identity() is not None
                data['trial_access_expired'] = trial_access_expired()
            if trial_identity():
                from charity_clarity_report import INSIGHT_VERSION
                data['trial_release'] = TRIAL_RELEASE_LABEL
                data['insight_report_version'] = INSIGHT_VERSION
                if os.environ.get('CE_PERMANENT_STAGING') == '1':
                    data['permanent_staging'] = True
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            if include_body: self.wfile.write(body)

        def _get(self, include_body):
            if self.path in ('/health', '/healthz'):
                return self._send_healthz(include_body)
            # This empty test form contains no credentials or results. Its API
            # calls still require the private trial key, including the master
            # passcode checks. No customer/backend data becomes public.
            asset_path=urlparse(self.path).path
            if browser_sign_in and self.path == staging_browser_sign_in.PATH:
                return staging_browser_sign_in.form(self, include_body=include_body)
            if browser_sign_in and asset_path in staging_browser_sign_in.EMPTY_ICONS:
                self.send_response(204)
                self.send_header('Cache-Control', 'public, max-age=300')
                self.end_headers()
                return
            test_assets={'/connector/final-four-validation.html','/ny-connector.js','/optimized-workflows.js'}
            if alerts is not None:
                test_assets.update(('/alerts-runner.html','/alerts-runner.js','/alerts-browser.js'))
            if trial_identity() and asset_path in test_assets:
                body,kind=lab_asset(self.path)
                self.send_response(200);self.send_header('Content-Type',kind)
                self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
                self.end_headers()
                if include_body:self.wfile.write(body)
                return
            if alerts is not None and (urlparse(self.path).path == '/api/alerts' or self.path.startswith('/api/alerts/')):
                from deployment.alerts import handle
                return handle(alerts,self,self.path,origin=LAB_ORIGIN,include_body=include_body,session_required_status=403)
            if alerts is not None and os.environ.get('CE_PERMANENT_STAGING') == '1' and trial_identity() and self.path.startswith('/api/tn-extension-demo/'):
                from deployment.tn_extensions_demo import handle
                return handle(alerts,self,origin=LAB_ORIGIN,include_body=include_body)
            session_asset = None
            session_evidence = False
            if (browser_sign_in and not asset_path.startswith(('/api/', '/admin/'))
                    and staging_browser_sign_in.valid_session(self.headers.get('Cookie', ''), key)):
                session_evidence = asset_path.startswith(('/state-snapshots/', '/state-evidence/'))
                if not session_evidence:
                    session_asset = lab_asset(self.path)
            if not session_evidence and session_asset is None and not self.authorized(): return
            if os.environ.get('CE_PERMANENT_STAGING') == '1' and trial_identity():
                target = staging_collector_entry(self.path)
                if target:
                    self.send_response(302)
                    self.send_header('Location', target)
                    self.send_header('Content-Length', '0')
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    return
            if self.path.startswith('/state-evidence/'):
                from deployment.search_history import serve as serve_search_evidence
                serve_search_evidence(self,include_body)
                return
            if self.path.startswith('/state-snapshots/'):
                from deployment.state_snapshots import serve
                serve(self,include_body)
                return
            if (self.path == '/api/lab/trial-export' and os.environ.get('CE_FINAL_FOUR_TRIAL') == '1'
                    and trial_identity() and durable is not None):
                # Authenticated evidence export before retiring this disposable
                # database. The approved pool never exposes this endpoint.
                with durable.transaction() as (connection, _):
                    evidence = {}
                    sources = {
                        'cc_lab_settings': ('SELECT * FROM cc_lab_settings',1),
                        'cc_lab_workflows': ("SELECT * FROM cc_lab_workflows WHERE scope NOT LIKE 'alerts:%'",1000),
                        'cc_lab_jobs': ("SELECT j.* FROM cc_lab_jobs j JOIN cc_lab_workflows w "
                                        "ON w.id=j.workflow_id WHERE w.scope NOT LIKE 'alerts:%'",40000),
                    }
                    for table,(query,limit) in sources.items():
                        count=connection.execute('SELECT count(*) AS n FROM ('+query+') AS allowed').fetchone()['n']
                        if count > limit:
                            return self._send_json(413, {'error': 'Trial export needs a paginated archival pass'})
                        evidence[table]=connection.execute(query).fetchall()
                data = json.loads(json.dumps(evidence, default=str))
                return self._send_json(200, {'app_version': master.APP_VERSION, 'evidence': data}, {'Cache-Control':'no-store'})
            if urlparse(self.path).path == '/api/lab/execution-build-audit' and durable is not None:
                try:
                    query = parse_qs(urlparse(self.path).query)
                    if set(query) != {'state','after','before'} or any(len(v)!=1 for v in query.values()):
                        raise ValueError('Expected state, after and before')
                    rows = durable.execution_build_audit(query['state'][0], float(query['after'][0]), float(query['before'][0]))
                except (ValueError, KeyError):
                    return self._send_json(400, {'error':'One state and a maximum one-hour interval required'})
                return self._send_json(200, {'jobs':rows}, {'Cache-Control':'no-store'})
            if self.path == '/api/lab/metrics':
                with lock: data = dict(telemetry)
                data['app_version'] = master.APP_VERSION
                data['instance'] = os.environ.get('RENDER_INSTANCE_ID', 'local')
                if capacity is not None: data['capacity'] = capacity.snapshot()
                if durable is not None: data['durable_queue'] = durable.metrics()
                if durable is not None and os.environ.get('CE_PERMANENT_STAGING')=='1':
                    try:
                        from deployment.storage_retention import Maintenance
                        data['storage_retention']=Maintenance(durable.pool).status()
                    except Exception as exc:data['storage_retention']={'error':type(exc).__name__}
                try:
                    import resource
                    data['process_peak_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                except ImportError: pass
                return self._send_json(200, data, {'Cache-Control':'no-store'})
            if self.path.startswith('/api/lab/workflows/') and durable is not None:
                from deployment.durable_queue import NotFound
                ident = self.path.removeprefix('/api/lab/workflows/')
                try: data = durable.status('private-performance-lab', ident)
                except NotFound: return self._send_json(404, {'error': 'Workflow not found'})
                except Exception: return self._send_json(503, {'error': 'Saved progress is temporarily unavailable'})
                return self._send_json(200, data, {'Cache-Control': 'no-store'})
            if durable is not None and self.path.startswith('/evidence/'):
                return self._send_json(409, {'error': 'Evidence execution is not enabled in the durable queue experiment'})
            asset = session_asset if session_asset is not None else lab_asset(self.path)
            if asset:
                body, kind = asset
                self.send_response(200)
                self.send_header('Content-Type', kind)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                if include_body: self.wfile.write(body)
                return
            # Evidence can trigger work in the master, so it stays private too.
            return super().do_GET() if include_body else super().do_HEAD()

        def do_GET(self): return self._get(True)
        def do_HEAD(self): return self._get(False)

        def do_POST(self):
            if browser_sign_in and self.path == staging_browser_sign_in.VERIFY_PATH:
                return staging_browser_sign_in.verify_unlock(self, key, LAB_ORIGIN, master.is_verified_internal_passcode)
            if browser_sign_in and self.path == staging_browser_sign_in.PATH:
                return staging_browser_sign_in.sign_in(self, key, LAB_ORIGIN)
            if alerts is not None and os.environ.get('CE_PERMANENT_STAGING') == '1' and trial_identity() and self.path == '/api/tn-extension-source':
                from deployment.tn_extension_refresh import handle_source
                return handle_source(alerts,master,self,LAB_ORIGIN)
            if alerts is not None and os.environ.get('CE_PERMANENT_STAGING') == '1' and trial_identity() and self.path == '/api/tn-extension-demo':
                from deployment.tn_extensions_demo import handle
                return handle(alerts,self,origin=LAB_ORIGIN,source_key=master.NY_CONNECTOR_SIGNING_KEY,source_version=master.APP_VERSION,verify_unlock=master.is_verified_internal_passcode)
            if alerts is not None and self.path.startswith('/api/alerts/'):
                if self.path == '/api/alerts/runner/lookup':
                    from deployment.alerts_browser import lookup
                    return lookup(alerts,master,self,LAB_ORIGIN)
                from deployment.alerts import handle
                authorization=self.headers.get('Authorization','')
                operator=authorization.startswith('Bearer ') and valid_authorization(authorization,key)
                return handle(alerts,self,self.path,origin=LAB_ORIGIN,operator=operator,session_required_status=403)
            if not self.authorized(): return
            if trial_access_expired() and self.path in ('/api/workflow', '/api/discover-names',
                    '/api/check', '/api/ny-connector', '/api/final-four-connector'):
                return self._send_json(503, {'code': 'PERFORMANCE_LAB_EXPIRED',
                    'error': 'The isolated Performance Lab access window has expired. No registry search was run.'})
            if trial_identity():
                if self.path == '/api/source-evidence' and durable is not None:
                    from deployment.desktop_source_evidence import handle_completion
                    return handle_completion(master,self,durable)
                if self.path == '/api/checks-completed' and durable is not None:
                    from deployment.checks_completed import handle as handle_checks_completed
                    return handle_checks_completed(master,self,durable)
                if self.path == '/api/workflow' and durable is not None:
                    from deployment.staging_workflows import handle
                    return handle(master, self, trial_queue=durable)
                if self.path in ('/api/final-four-connector', '/api/ny-connector', '/api/identity-review', '/api/report', '/api/head-start'):
                    return super().do_POST()
                if self.path == '/api/discover-names':
                    # The approved master already bounds concurrent discovery;
                    # its implementation and source set are unchanged.
                    return super().do_POST()
            if durable is not None:
                from deployment.durable_queue import normalize_submission, Conflict, QueueFull, NotFound
                try:
                    if self.path != '/api/lab/workflows':
                        # Consume bounded ignored bodies before closing a rejected
                        # or cancellation request. Unread bytes can reset the TCP
                        # connection before the client receives our JSON response.
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 <= length <= 32768: raise ValueError('Invalid request size')
                        self.rfile.read(length)
                    if self.path == '/api/lab/workflows':
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 32768: raise ValueError('Workflow input must be 1–32768 bytes')
                        payload = normalize_submission(json.loads(self.rfile.read(length)), master.SUPPORTED_STATES)
                        ident, created = durable.submit('private-performance-lab', self.headers.get('Idempotency-Key'),
                            payload, master.APP_VERSION, (*master.IDENTITY_STATES, 'IRS'))
                        return self._send_json(202 if created else 200,
                            {'id': ident, 'created': created, 'progress_url': '/api/lab/workflows/'+ident}, {'Cache-Control': 'no-store'})
                    if self.path.startswith('/api/lab/workflows/') and self.path.endswith('/cancel'):
                        ident = self.path.removeprefix('/api/lab/workflows/').removesuffix('/cancel')
                        durable.cancel('private-performance-lab', ident)
                        return self._send_json(202, {'id': ident, 'cancel_requested': True})
                    if self.path.startswith('/api/lab/workflows/') and self.path.endswith('/release-external'):
                        ident = self.path.removeprefix('/api/lab/workflows/').removesuffix('/release-external')
                        durable.release_external_slots('private-performance-lab', ident)
                        return self._send_json(200, {'id': ident, 'external_slots_released': True})
                    if self.path in ('/api/check', '/api/discover-names', '/api/ny-connector'):
                        return self._send_json(409, {'error': 'Use the durable lab workflow endpoint; direct execution is disabled'})
                    return self._send_json(404, {'error': 'Not found'})
                except Conflict as exc: return self._send_json(409, {'error': str(exc)})
                except QueueFull as exc: return self._send_json(429, {'error': str(exc)})
                except NotFound: return self._send_json(404, {'error': 'Workflow not found'})
                except (ValueError, TypeError, UnicodeError): return self._send_json(400, {'error': 'Invalid workflow input or idempotency key'})
                except Exception: return self._send_json(503, {'error': 'Workflow persistence unavailable; retry with the same idempotency key'})
            if self.path == '/api/ny-connector':
                return self._send_json(503, {'error':'An isolated New York browser collector has not been configured in this lab.'})
            from deployment.lab_capacity import REQUEST_GROUP, REQUEST_TIMING
            group = 'lab:other'
            if self.path in ('/api/check', '/api/discover-names'):
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 131072: raise ValueError('Invalid request size')
                    raw = self.rfile.read(length)
                    payload = json.loads(raw)
                    if not isinstance(payload, dict): raise ValueError('Object required')
                    import re
                    ein = re.sub(r'\D', '', str(payload.get('ein', '')))
                    group = 'lab:' + ein if len(ein) == 9 else 'lab:invalid'
                    self.rfile = io.BytesIO(raw)
                except (ValueError, TypeError):
                    return self._send_json(400, {'error': 'Invalid lab request body.'})
            group_token = REQUEST_GROUP.set(group)
            timing_token = REQUEST_TIMING.set({'started': time.monotonic()})
            with lock:
                telemetry['active_requests'] += 1
                telemetry['peak_requests'] = max(telemetry['peak_requests'], telemetry['active_requests'])
            try:
                return super().do_POST()
            finally:
                REQUEST_TIMING.reset(timing_token)
                REQUEST_GROUP.reset(group_token)
                with lock:
                    telemetry['active_requests'] -= 1
                    telemetry['completed_requests'] += 1
    return LabHandler


def main():
    validate_environment(os.environ)
    install_http_egress_guard()
    import registry_snapshot_server as master
    # Private lab credential, distinct from the existing staging access code.
    master.ADMIN_PASSCODE = os.environ['CE_LAB_ACCESS_KEY']
    capacity = None
    durable = None
    supervisor = None
    supervisor_thread = None
    if os.environ.get('CE_LAB_DURABLE_QUEUE') == '1':
        from deployment.durable_queue import Queue
        durable = Queue(os.environ['CE_LAB_DATABASE_URL'], ny_enabled=os.environ.get('CE_LAB_NY_BROWSER') == '1')
        limits = {s: 4 for s in master.SUPPORTED_STATES}
        limits.update(ME=1, AR=1, FL=3, IRS=4, NY=2)
        durable.initialize(master.APP_VERSION, limits,
                           workflow_limit=int(os.environ.get('CE_LAB_WORKFLOW_LIMIT', '15')))
        from deployment.checks_completed import initialize as initialize_checks_completed
        try:
            initialize_checks_completed(durable.pool)
        except Exception:
            print('Usage ledger initialization unavailable; registry service remains enabled.', flush=True)
        if os.environ.get('CE_LAB_QUEUE_WORKER') == '1':
            from deployment.queue_worker import Supervisor
            supervisor = Supervisor(durable, master.APP_VERSION, int(os.environ.get('CE_LAB_WORKER_SLOTS', '8')))
            supervisor_thread = threading.Thread(target=supervisor.run, daemon=True, name='lab-worker-supervisor')
            supervisor_thread.start()
    elif os.environ.get('CE_LAB_FAIR_CAPACITY') == '1':
        from deployment.lab_capacity import install
        capacity = install(master, int(os.environ['CE_MAX_BROWSER_LOOKUPS']))
    alerts=None
    if durable is not None and os.environ.get('CE_PERMANENT_STAGING')=='1' and os.environ.get('CE_LAB_ROLE')=='api':
        from deployment.alerts import Alerts
        try:
            alerts=Alerts(durable,master.SUPPORTED_STATES,master.APP_VERSION,master)
            alerts.initialize()
        except Exception as exc:
            alerts=None
            print('Alerts initialization unavailable: '+type(exc).__name__,flush=True)
    master.RegistrySnapshotHandler = build_handler(master, master.ADMIN_PASSCODE, capacity, durable, alerts)
    if durable is None:
        master.main()
        return
    import signal
    from http.server import ThreadingHTTPServer
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer((master.HOST, master.PORT), master.RegistrySnapshotHandler) as server:
        def stop(*args):
            if supervisor: supervisor.stop()
            threading.Thread(target=server.shutdown, daemon=True).start()
        for sig in (signal.SIGINT, signal.SIGTERM): signal.signal(sig, stop)
        stop_cleanup = threading.Event()
        cleanup_thread = None
        if os.environ.get('CE_PERMANENT_STAGING') == '1' and os.environ.get('CE_LAB_ROLE') == 'api':
            from deployment import state_snapshots
            def clean_unused_captures():
                while not stop_cleanup.wait(60):
                    try:
                        from deployment.storage_retention import Maintenance
                        report=Maintenance(durable.pool).batch()
                        if report.get('deferred_stages') or any(report.get(k) for k in ('backfilled','deleted_snapshots','trimmed_jobs','deleted_events')):
                            print('Storage retention: '+json.dumps(report),flush=True)
                    except Exception as exc:
                        print(f'Snapshot cleanup deferred: {type(exc).__name__}',flush=True)
            cleanup_thread=threading.Thread(target=clean_unused_captures,daemon=True,name='lab-snapshot-cleanup')
            cleanup_thread.start()
            print('Storage retention enabled: Aurora archives 24 hours; old job payloads/events 10 days; checked every 60 seconds while idle.',flush=True)
        alerts_thread=None
        if alerts is not None:
            def monitor_alerts():
                next_expiry=0
                while not stop_cleanup.wait(12):
                    try:
                        if time.monotonic()>=next_expiry:
                            alerts.expire_history()
                            alerts.prune_artifacts()
                            next_expiry=time.monotonic()+600
                        alerts.tick()
                    except Exception as exc:
                        print('Alerts monitoring deferred: '+type(exc).__name__,flush=True)
            alerts_thread=threading.Thread(target=monitor_alerts,daemon=True,name='charityclarity-alerts')
            alerts_thread.start()
        try: server.serve_forever()
        finally:
            stop_cleanup.set()
            if alerts_thread:alerts_thread.join(2)
            if cleanup_thread:cleanup_thread.join(2)
            if supervisor:
                supervisor.stop()
                supervisor_thread.join(25)
            durable.close()


if __name__ == '__main__':
    main()

