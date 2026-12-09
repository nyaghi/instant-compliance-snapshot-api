// One background pass over a completed Standard run. Rows are immutable snapshots.
function createPostRunRecovery({lookup, contains, commit, display, rowBusy, historyOnly, statusLabel, observe}) {
  let active;
  const digits = value => String(value || '').replace(/\D/g, '');
  const snapshot = row => /^\/state-snapshots\/[a-f0-9]{64}\.pdf$/.test(row.evidence_url || '');
  function history(row) {
    const match = /^\/state-evidence\/([a-f0-9]{64})\/search-history\.pdf$/.exec(row.search_history_url || '');
    return !!match && (!row.evidence_bundle_url || row.evidence_bundle_url === '/state-evidence/' + match[1] + '/evidence.zip');
  }
  function protectedRow(row) {
    return !!(row.identity_review?.candidates?.length || row.identity_review_decision || row.confirmation_required ||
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
  async function run(rows, context, job) {
    for (const row of rows) {
      if (job.signal.aborted) break;
      const kind = plan(row);
      if (!kind || !contains(row)) continue;
      const started = performance.now();
      const audit = {state:row.state, kind, first_status:row.status, first_reason:row.reason_code || row.status_reason || '',
        first_evidence:row.evidence_url || row.search_history_url || '', first_comments:row.comments || row.source_note || ''};
      let outcome = 'unresolved';
      job.row = row;
      rowBusy(row, true);
      display((kind === 'status' ? 'Retrying ' : 'Recovering evidence for ') + row.state + '…');
      try {
        const attempt = async () => {
          const at = performance.now();
          const next = await lookup(row, context, job.signal);
          audit.retry_status = next?.status || '';
          audit.retry_reason = next?.reason_code || next?.status_reason || '';
          audit.attempts.push({status:audit.retry_status, reason:audit.retry_reason, elapsed_ms:Math.round(performance.now()-at)});
          return next;
        };
        audit.attempts = [];
        let next = await attempt();
        if (kind === 'status' && row.state === 'OK' && next?.state === row.state &&
            /^\d{9}$/.test(digits(row.ein)) && digits(next.ein) === digits(row.ein) &&
            audit.retry_reason === 'OK_SEARCH_INCOMPLETE' && plan(next) === 'status' &&
            !next.source_availability?.terminal && !job.signal.aborted && contains(row)) {
          display('Retrying Oklahoma (2 of 2)…');
          next = await attempt();
        }
        const update = improved(row, next, kind);
        if (update && !job.signal.aborted && contains(row)) {
          commit(row, update);
          outcome = 'recovered';
        }
      } catch (error) {
        audit.error = error?.name || 'Error';
      } finally {
        job.row = undefined;
        rowBusy(row, false);
        observe({...audit, outcome:job.signal.aborted ? 'cancelled' : outcome, elapsed_ms:Math.round(performance.now()-started)});
      }
    }
  }
  return {
    isRetrying(row) { return !!row && active?.row === row; },
    start(rows, context) {
      if (active || !rows.some(plan)) return;
      const controller = new AbortController();
      const job = {controller, signal:controller.signal};
      active = job;
      job.done = run(rows, context, job).finally(() => {
        if (active === job) { active = undefined; display(''); }
      });
      return job.done;
    },
    stop() { if (active) { active.controller.abort(); return active.done; } }
  };
}
