// One background pass over a completed Standard run. Rows are immutable snapshots.
function createPostRunRecovery({lookup, contains, commit, display, rowBusy, historyOnly, statusLabel, observe}) {
  let active;
  const manualInFlight = new WeakMap();
  const digits = value => String(value || '').replace(/\D/g, '');
  const snapshot = row => /^\/state-snapshots\/[a-f0-9]{64}\.pdf$/.test(row.evidence_url || '');
  function history(row) {
    const match = /^\/state-evidence\/([a-f0-9]{64})\/search-history\.pdf$/.exec(row.search_history_url || '');
    return !!match && (!row.evidence_bundle_url || row.evidence_bundle_url === '/state-evidence/' + match[1] + '/evidence.zip');
  }
  function protectedRow(row) {
    return !!(row.identity_review?.candidates?.length || row.identity_review_decision || row.confirmation_required ||
      (row.state === 'OK' && ['OK_FILING_IDENTITY_REVIEW','OK_FILING_PERIOD_REVIEW'].includes(row.reason_code)) ||
      (row.state === 'MA' && [row.reason_code, row.status_reason].includes('MA_SELECTED_ACCOUNT_MISSING_EIN')) ||
      (row.state === 'MS' && row.reason_code === 'MS_SEARCH_COOLDOWN') ||
      row.identity_review_evidence_final || /maintenance/i.test(row.reason_code || '') ||
      /\b(?:under maintenance|temporarily unavailable due to (?:system |scheduled )?maintenance)\b/i.test(row.raw_status_text || ''));
  }
  function unresolved(row) {
    const pending = /^(?:Needs Review|Review required|Unable to Confirm|Unable to Verify|Site Not Reachable|No Confirmed Match|Unknown|Runner Timeout|Browser Verification Required|Search timed out|Registry check incomplete)$/i;
    return pending.test(statusLabel(row)) || pending.test(row.status) && statusLabel(row) !== 'Not Doing Business in Massachusetts';
  }
  function plan(row) {
    if (protectedRow(row)) return '';
    if (unresolved(row)) return 'status';
    if (!row.status || row.success === false) return '';
    return (historyOnly(row) ? history(row) : snapshot(row)) ? '' : 'evidence';
  }
  function improved(first, next, kind) {
    const ein = digits(first.ein);
    if (!next || !/^\d{9}$/.test(ein) || digits(next.ein) !== ein || next.state !== first.state ||
        !next.status || next.success === false || protectedRow(next) || unresolved(next)) return;
    if (kind === 'status') return {...next, _request_id:first._request_id,
      reviewed_alternate_names:first.reviewed_alternate_names ?? next.reviewed_alternate_names};
    if (statusLabel(first) !== statusLabel(next) || historyOnly(first) !== historyOnly(next)) return;
    if (historyOnly(first)) {
      if (!history(next)) return;
      return {...first, search_history_url:next.search_history_url, evidence_bundle_url:next.evidence_bundle_url};
    }
    if (!snapshot(next)) return;
    const id = String(first.matched_registry_identifier || '').trim();
    if (id ? id !== String(next.matched_registry_identifier || '').trim() :
        !(digits(first.verified_registry_ein) === ein && digits(next.verified_registry_ein) === ein &&
        first.matched_registry_name && first.matched_registry_name === next.matched_registry_name)) return;
    return {...first, evidence_url:next.evidence_url, evidence_capture:next.evidence_capture,
      evidence_metrics:next.evidence_metrics};
  }
  async function run(context, job) {
    const queue = job.queue;
    while (queue.length && !job.signal.aborted) {
      const entry = queue.shift();
      const {row, retryAt} = entry;
      job.current = entry;
      if (retryAt && retryAt > performance.now()) {
        await new Promise(resolve => {
          const done = () => {
            clearTimeout(timer);
            job.signal.removeEventListener('abort', done);
            resolve();
          };
          const timer = setTimeout(done, retryAt - performance.now());
          job.signal.addEventListener('abort', done, {once:true});
        });
      }
      if (job.signal.aborted) break;
      const kind = plan(row);
      if (!kind || !contains(row) || manualInFlight.has(row)) {
        job.current = undefined;
        entry.finish?.();
        continue;
      }
      const started = performance.now();
      const audit = {state:row.state, kind, first_status:row.status, first_reason:row.reason_code || row.status_reason || '',
        first_evidence:row.evidence_url || row.search_history_url || '', first_comments:row.comments || row.source_note || ''};
      if (retryAt) audit.retry_number = 2;
      let outcome = 'unresolved';
      job.row = row;
      rowBusy(row, true);
      display((kind === 'status' ? 'Retrying ' : 'Recovering evidence for ') + row.state + (retryAt ? ' (2 of 2)…' : kind === 'status' && row.state === 'OK' ? ' (1 of 2)…' : '…'));
      try {
        const attempt = async (source = row) => {
          const at = performance.now();
          const next = await lookup(source, context, job.signal);
          audit.retry_status = next?.status || '';
          audit.retry_reason = next?.reason_code || next?.status_reason || '';
          audit.attempts.push({status:audit.retry_status, reason:audit.retry_reason, elapsed_ms:Math.round(performance.now()-at)});
          return next;
        };
        audit.attempts = [];
        let next = await attempt();
        if (kind === 'status' && row.state === 'OK' && next?.state === row.state &&
            /^\d{9}$/.test(digits(row.ein)) && digits(next.ein) === digits(row.ein) &&
            ['OK_SEARCH_INCOMPLETE','OK_CERTIFICATE_READ_INCOMPLETE','OK_CONNECTOR_DEADLINE','OK_FORM_NO_RESULT','OK_SEARCH_DEADLINE'].includes(audit.retry_reason) && plan(next) === 'status' &&
            !next.source_availability?.terminal && !job.signal.aborted && contains(row)) {
          display('Retrying Oklahoma (2 of 2)…');
          next = await attempt({...row, ...next, reviewed_alternate_names:row.reviewed_alternate_names});
        }
        const update = improved(row, next, kind);
        if (update && !job.signal.aborted && contains(row)) {
          commit(row, update);
          outcome = 'recovered';
        } else if (!retryAt && kind === 'status' && row.state === 'MS' && next?.state === 'MS' &&
                   row.reason_code !== 'MS_SEARCH_ACCESS_DENIED' && next.reason_code === 'MS_SEARCH_INTERRUPTED' && plan(next) === 'status' &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   !job.signal.aborted && !next.source_availability?.terminal && contains(row)) {
          queue.push({row, retryAt:performance.now() + 10000});
          audit.second_retry_queued = true;
        } else if (kind === 'status' && row.state === 'OK' && next?.state === row.state &&
                   ['OK_FILING_IDENTITY_REVIEW','OK_FILING_PERIOD_REVIEW','OK_CERTIFICATE_READ_INCOMPLETE'].includes(next.reason_code) && next.comments &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   !job.signal.aborted && contains(row)) {
          // Preserve the original evidence. The completed retry identified
          // specific filings, which is a more useful handoff than a timeout.
          commit(row, {...row, reason_code:next.reason_code, status_reason:next.reason_code,
            comments:next.comments, source_note:next.comments, raw_status_text:next.comments,
            ...(next.reason_code==='OK_FILING_PERIOD_REVIEW' && snapshot(next) ? {evidence_url:next.evidence_url,evidence_capture:next.evidence_capture} : {}),
            ...(['OK_CERTIFICATE_READ_INCOMPLETE','OK_FILING_PERIOD_REVIEW'].includes(next.reason_code) && next.source_url ?
              {source_url:next.source_url,matched_registry_identifier:next.matched_registry_identifier,
               matched_registry_name:next.matched_registry_name} : {})});
        }
      } catch (error) {
        audit.error = error?.name || 'Error';
      } finally {
        if (job.signal.aborted) audit.cancel_reason = job.stopReason;
        job.current = undefined;
        job.row = undefined;
        rowBusy(row, false);
        observe({...audit, outcome:job.signal.aborted ? 'cancelled' : outcome, elapsed_ms:Math.round(performance.now()-started)});
        entry.finish?.();
      }
    }
  }
  return {
    isRetrying(row) { return !!row && active?.row === row; },
    retryRow(row, manualLookup) {
      if (manualInFlight.has(row)) return manualInFlight.get(row);
      if (!contains(row)) return;
      // Join a lookup already in progress, or move its pending entry to the front.
      // The active lookup keeps its connector and the remaining rows keep their turn.
      if (active && !active.signal.aborted && plan(row)) {
        const index = active.queue.findIndex(entry => entry.row === row);
        const entry = active.current?.row === row ? active.current :
          index >= 0 ? active.queue.splice(index, 1)[0] : undefined;
        if (entry) {
          if (entry !== active.current) active.queue.unshift(entry);
          if (!entry.requested) entry.requested = new Promise(resolve => { entry.finish = resolve; });
          return entry.requested;
        }
      }
      const promise = Promise.resolve().then(manualLookup).finally(() => manualInFlight.delete(row));
      manualInFlight.set(row, promise);
      return promise;
    },
    start(rows, context) {
      if (active || !rows.some(plan)) return;
      const controller = new AbortController();
      const job = {controller, signal:controller.signal, queue:rows.map(row => ({row}))};
      active = job;
      job.done = run(context, job).finally(() => {
        job.current?.finish?.();
        for (const entry of job.queue) {
          const kind = plan(entry.row);
          if (kind && job.signal.aborted)
            observe({state:entry.row.state, kind, outcome:'cancelled_before_start', attempts:[], cancel_reason:job.stopReason});
          entry.finish?.();
        }
        if (active === job) { active = undefined; display(''); }
      });
      return job.done;
    },
    stop(reason = "stopped") { if (active) { active.stopReason = reason; active.controller.abort(); return active.done; } }
  };
}
