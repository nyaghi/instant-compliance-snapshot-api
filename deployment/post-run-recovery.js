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
      (row.state === 'OK' && row.ok_automatic_recovery?.schema === 1 && row.ok_automatic_recovery.phase === 'complete') ||
      (row.state === 'MA' && [row.reason_code, row.status_reason].includes('MA_SELECTED_ACCOUNT_MISSING_EIN')) ||
      (row.state === 'MS' && row.reason_code === 'MS_SEARCH_COOLDOWN') ||
      (row.state === 'NY' && row.reason_code === 'NY_SOURCE_UNRESPONSIVE') ||
      (row.state === 'DC' && row.reason_code === 'DC_BOSS_SOURCE_UNRESPONSIVE') ||
      (row.state === 'NC' && row.success === false && row.source_availability?.schema === 1 && row.source_availability.kind === 'rate_limited' &&
        row.source_availability.signal === 'NY_CONNECTOR_NC_RATE_LIMITED' &&
        row.nc_automatic_recovery?.schema === 1 && row.nc_automatic_recovery.exhausted === true &&
        row.nc_automatic_recovery.attempts === 1 && row.nc_automatic_recovery.reason === 'NY_CONNECTOR_NC_RATE_LIMITED') ||
      row.identity_review_evidence_final || /maintenance/i.test(row.reason_code || '') ||
      /\b(?:under maintenance|temporarily unavailable due to (?:system |scheduled )?maintenance)\b/i.test(row.raw_status_text || ''));
  }
  function unresolved(row) {
    const pending = /^(?:Needs Review|Review required|Unable to Confirm|Unable to Verify|Site Not Reachable|No Confirmed Match|Unknown|Runner Timeout|Browser Verification Required|Search timed out|Registry check incomplete)$/i;
    return pending.test(statusLabel(row)) || pending.test(row.status) && statusLabel(row) !== 'Not Doing Business in Massachusetts';
  }
  const georgiaRecordKey = candidate => JSON.stringify(['identifier','name','ein','location','raw_status','expiration','initial','license_category']
    .map(key => candidate[key] ?? ''));
  function optionalGeorgiaCandidates(row) {
    if (row.state !== 'GA' || row.success !== true || row.confirmation_required || row.identity_review_decision ||
        row.identity_review_evidence_final) return;
    const review = row.identity_review, candidates = review?.candidates;
    if (review?.scope !== 'this_snapshot' || !review.token || review.search_complete !== true || review.exclusive !== false ||
        !Array.isArray(candidates) || candidates.length < 1 || candidates.length > 3 ||
        !candidates.every(candidate => candidate?.id && candidate.name && !candidate.decision) ||
        new Set(candidates.map(candidate => candidate.id)).size !== candidates.length ||
        new Set(candidates.map(georgiaRecordKey)).size !== candidates.length) return;
    if (row.matched_registry_identifier && candidates.some(candidate =>
        candidate.identifier === row.matched_registry_identifier && candidate.name === row.matched_registry_name)) return candidates;
  }
  function requiredGeorgiaCandidates(row) {
    const review = row.identity_review, candidates = review?.candidates;
    if (row.state !== 'GA' || row.success !== false || row.status !== 'Unable to Confirm' ||
        row.confirmation_required !== true || row.identity_review_decision || row.identity_review_evidence_final ||
        review?.scope !== 'this_snapshot' || !review.token || review.search_complete !== true || review.exclusive !== false ||
        !Array.isArray(candidates) || candidates.length < 1 || candidates.length > 3 ||
        !candidates.every(candidate => candidate?.id && candidate.name && !candidate.decision) ||
        new Set(candidates.map(candidate => candidate.id)).size !== candidates.length) return;
    return candidates;
  }
  function freshGeorgiaReview(first, next) {
    const review = next?.identity_review, candidates = review?.candidates;
    // A completed retry may need an identity decision or retain optional
    // cards beside its calculated status. Transfer its complete fresh signed
    // response; recovery never accepts or rejects any identity.
    const optional = Array.isArray(candidates) && next?.success === true && !unresolved(next) && !next.confirmation_required && snapshot(next) &&
      candidates.some(candidate => candidate && candidate.identifier === next.matched_registry_identifier &&
        candidate.name === next.matched_registry_name);
    const required = Array.isArray(candidates) && next?.success === false && next.confirmation_required === true &&
      next.status === 'Unable to Confirm' && candidates.every(candidate => candidate && snapshot(candidate));
    return first.state === 'GA' && next?.state === 'GA' &&
      next.organization_name === first.organization_name && !next.identity_review_decision &&
      !next.identity_review_evidence_final &&
      review?.search_complete === true && review.exclusive === false &&
      Array.isArray(candidates) && candidates.length > 0 && candidates.length <= 3 &&
      candidates.every(candidate => candidate?.id && candidate.name && !candidate.decision) &&
      new Set(candidates.map(candidate => candidate.id)).size === candidates.length &&
      (optional || required);
  }
  function californiaCandidateEvidence(row) {
    const review = row.identity_review;
    if (row.state !== 'CA' || row.confirmation_required !== true || row.identity_review_decision ||
        row.identity_review_evidence_final || review?.scope !== 'this_snapshot' || !review.token ||
        !Array.isArray(review.candidates) || !review.candidates.length || review.candidates.length > 3) return;
    const candidates = review.candidates;
    if (candidates.some(c => !c.id || !c.identifier || !c.name || c.decision) ||
        new Set(candidates.map(c => c.id)).size !== candidates.length) return;
    return candidates.some(c => !snapshot(c)) ? candidates : undefined;
  }
  function plan(row) {
    if (californiaCandidateEvidence(row)) return 'candidate-evidence';
    const requiredGeorgia = requiredGeorgiaCandidates(row);
    if (requiredGeorgia?.some(candidate => !snapshot(candidate))) return 'ga-candidate-evidence';
    const candidates = optionalGeorgiaCandidates(row);
    if (candidates && (!snapshot(row) || candidates.some(candidate => !snapshot(candidate))) && !unresolved(row)) return 'evidence';
    if (protectedRow(row)) return '';
    if (unresolved(row)) return 'status';
    if (!row.status || row.success === false) return '';
    return (historyOnly(row) ? history(row) : snapshot(row)) ? '' : 'evidence';
  }
  function improved(first, next, kind) {
    const ein = digits(first.ein);
    if (kind === 'ga-candidate-evidence') {
      const prior = requiredGeorgiaCandidates(first), fresh = next && requiredGeorgiaCandidates(next);
      if (!prior || !fresh || !/^\d{9}$/.test(ein) || digits(next.ein) !== ein ||
          next.organization_name !== first.organization_name || prior.length !== fresh.length || !fresh.every(snapshot)) return;
      for (const key of ['computed_due_date','registration_date','renewal_date','matched_registry_identifier','matched_registry_name']) {
        if ((first[key] ?? '') !== (next[key] ?? '')) return;
      }
      // Legacy exempt entries can have the same visible facts and no license
      // number. Preserve their multiplicity, without treating new session IDs
      // as stable record IDs or assigning an old decision to a new candidate.
      const facts = candidates => JSON.stringify(candidates.map(georgiaRecordKey).sort());
      if (facts(prior) !== facts(fresh)) return;
      return {...next, _request_id:first._request_id,
        reviewed_alternate_names:first.reviewed_alternate_names ?? next.reviewed_alternate_names};
    }
    if (kind === 'candidate-evidence') {
      const prior = californiaCandidateEvidence(first), review = next?.identity_review;
      if (!prior || !/^\d{9}$/.test(ein) || next?.state !== 'CA' || digits(next.ein) !== ein ||
          next.confirmation_required !== true || next.identity_review_decision || next.identity_review_evidence_final ||
          review?.scope !== 'this_snapshot' || !review.token || !Array.isArray(review.candidates) ||
          review.candidates.length !== prior.length) return;
      for (const key of ['status','computed_due_date','registration_date','renewal_date',
                         'matched_registry_identifier','matched_registry_name']) {
        if ((first[key] ?? '') !== (next[key] ?? '')) return;
      }
      let added = false;
      for (const candidate of prior) {
        const fresh = review.candidates.find(c => c.id === candidate.id);
        if (!fresh || fresh.decision || ['identifier','name','ein','location','raw_status','expiration','source_url']
            .some(key => (fresh[key] ?? '') !== (candidate[key] ?? ''))) return;
        if (snapshot(candidate) && !snapshot(fresh)) return;
        if (!snapshot(candidate) && snapshot(fresh)) added = true;
      }
      if (!added) return;
      // Evidence URLs are covered by the new signed review. Keep that complete
      // response together; never graft a new URL onto the earlier signed token.
      return {...next, _request_id:first._request_id,
        reviewed_alternate_names:first.reviewed_alternate_names ?? next.reviewed_alternate_names};
    }
    const candidates = optionalGeorgiaCandidates(first);
    if (kind === 'evidence' && candidates) {
      const fresh = next && optionalGeorgiaCandidates(next);
      if (!fresh || !/^\d{9}$/.test(ein) || digits(next.ein) !== ein || first.status !== next.status ||
          next.state !== first.state || next.organization_name !== first.organization_name ||
          candidates.length !== fresh.length || !snapshot(next) || !fresh.every(snapshot)) return;
      for (const key of ['computed_due_date','registration_date','renewal_date','matched_registry_identifier','matched_registry_name']) {
        if ((first[key] ?? '') !== (next[key] ?? '')) return;
      }
      const priorKeys = new Set(candidates.map(georgiaRecordKey));
      if (!fresh.every(candidate => priorKeys.has(georgiaRecordKey(candidate)))) return;
      const selected = fresh.find(candidate => candidate.identifier === next.matched_registry_identifier &&
        candidate.name === next.matched_registry_name);
      if (selected?.evidence_url !== next.evidence_url) return;
      // Snapshot URLs are part of the signed review. Keep the retry's whole
      // response and token together so a subsequent decision retains evidence.
      // GA issues a new detail URL and signed candidate ID for each search;
      // compare the stable license/name/source facts, not those session keys.
      return {...next, _request_id:first._request_id,
        reviewed_alternate_names:first.reviewed_alternate_names ?? next.reviewed_alternate_names};
    }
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
        job.row = row;
        rowBusy(row, true);
        job.display('Waiting ' + Math.ceil((retryAt - performance.now()) / 1000) + ' seconds before retrying ' + row.state + ' (2 of 2)…');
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
      if (job.signal.aborted) {
        if (job.row === row) { job.row = undefined; rowBusy(row, false); }
        break;
      }
      const kind = plan(row);
      if (!kind || !contains(row) || manualInFlight.has(row)) {
        if (job.row === row) { job.row = undefined; rowBusy(row, false); }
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
      job.display((kind === 'status' ? 'Retrying ' : 'Recovering evidence for ') + row.state + (retryAt ? ' (2 of 2)…' : kind === 'status' && row.state === 'OK' ? ' (1 of 2)…' : '…'));
      try {
        const attempt = async (source = row, finalStatusRetry = false) => {
          const at = performance.now();
          const next = await lookup(source, context, job.signal, finalStatusRetry);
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
          job.display('Retrying Oklahoma (2 of 2)…');
          next = await attempt({...row, ...next, reviewed_alternate_names:row.reviewed_alternate_names}, true);
        }
        const update = improved(row, next, kind);
        if (update && !job.signal.aborted && contains(row)) {
          commit(row, update);
          outcome = 'recovered';
        } else if (kind === 'status' && ['AR','PA'].includes(row.state) && next?.state === row.state &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(next.ein) === digits(row.ein) &&
                   next.status === 'Site Not Reachable' && next.success === false &&
                   next.source_availability?.schema === 1 &&
                   ((row.state === 'AR' && next.source_availability.kind === 'source_error' &&
                     ['AR_SOURCE_ACCESS_BLOCKED','AR_INITIAL_SOURCE_UNREACHABLE','AR_SOURCE_MAINTENANCE'].includes(next.source_availability.signal)) ||
                    (row.state === 'PA' && next.source_availability.kind === 'transport_error' &&
                     next.source_availability.signal === 'PA_SOURCE_TRANSPORT_FAILED')) &&
                   !protectedRow(next) && !next.matched_registry_identifier && !next.matched_registry_name && !next.evidence_url &&
                   next.comments && !job.signal.aborted && contains(row)) {
          // The retry established source failure, not filing status. Retain
          // any original attempt history when the failed source has no export.
          commit(row, {...next, _request_id:row._request_id,
            ...(history(next) ? {} : {search_history_url:row.search_history_url,evidence_bundle_url:row.evidence_bundle_url}),
            reviewed_alternate_names:row.reviewed_alternate_names ?? next.reviewed_alternate_names});
          outcome = 'source_unavailable';
        } else if (kind === 'status' && row.state === 'OK' && row.reason_code === 'OK_SEARCH_INCOMPLETE' &&
                   ['Unable to Confirm','Review required'].includes(row.status) &&
                   next?.state === 'OK' && next.reason_code === 'OK_SEARCH_INCOMPLETE' &&
                   next.status === 'Site Not Reachable' && next.success === false &&
                   next.source_availability?.schema === 1 && next.source_availability.kind === 'source_error' &&
                   next.source_availability.signal === 'OK_SEARCH_VERIFICATION_PENDING' && next.source_availability.terminal === false &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   !protectedRow(next) && !next.matched_registry_identifier && !next.matched_registry_name && !next.evidence_url &&
                   next.comments && history(next) && !job.signal.aborted && contains(row)) {
          // A completed recovery can establish source unavailability without
          // establishing registration. Keep its fresh incomplete search history
          // and source classification, rather than the earlier generic review.
          commit(row, {...next, _request_id:row._request_id,
            reviewed_alternate_names:row.reviewed_alternate_names ?? next.reviewed_alternate_names});
          outcome = 'source_unavailable';
        } else if (kind === 'status' && row.state === 'OK' && next?.state === 'OK' &&
                   next.reason_code === 'OK_SEARCH_RESULTS_INCOMPLETE' &&
                   next.status === 'Unable to Confirm' && next.success === false &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   !protectedRow(next) && !next.matched_registry_identifier && !next.matched_registry_name &&
                   !next.evidence_url && next.comments && history(next) &&
                   !job.signal.aborted && contains(row)) {
          // The fresh source was reachable but its pagination is unfinished.
          // Preserve that distinction and its history without claiming a negative.
          commit(row, {...next, _request_id:row._request_id,
            reviewed_alternate_names:row.reviewed_alternate_names ?? next.reviewed_alternate_names});
          outcome = 'search_incomplete';
        } else if (kind === 'status' && (row.state === 'NV' || freshGeorgiaReview(row, next) ||
                   (row.state === 'DC' && next?.dc_discovery_source === 'dc-boss-discovery-v1' &&
                    next.organization_name === row.organization_name) ||
                   (row.state === 'OK' && next?.reason_code === 'OK_CERTIFICATE_IDENTITY_REVIEW')) &&
                   next?.state === row.state &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   next.identity_review?.scope === 'this_snapshot' && next.identity_review.token &&
                   next.identity_review.candidates?.length && !job.signal.aborted && contains(row)) {
          // Preserve the fresh signed decision and its attached evidence together.
          commit(row, {...next, _request_id:row._request_id,
            reviewed_alternate_names:row.reviewed_alternate_names ?? next.reviewed_alternate_names});
          outcome = 'identity_review';
        } else if (!retryAt && kind === 'status' && row.state === 'MS' && row.reason_code !== 'MS_PARTIAL_SEARCH_DENIED' && next?.state === 'MS' &&
                   ((row.reason_code !== 'MS_SEARCH_ACCESS_DENIED' && next.reason_code === 'MS_SEARCH_INTERRUPTED') ||
                    (row.reason_code === 'MS_SEARCH_ACCESS_DENIED' && next.reason_code === 'MS_SEARCH_ACCESS_DENIED' &&
                     [row, next].every(result => result.status === 'Site Not Reachable' && result.success === false &&
                       result.source_availability?.schema === 1 && result.source_availability.kind === 'source_error' &&
                       result.source_availability.signal === 'MS_SEARCH_ACCESS_DENIED' && result.source_availability.terminal === false))) &&
                   plan(next) === 'status' &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   !job.signal.aborted && !next.source_availability?.terminal && contains(row)) {
          const delay = row.reason_code === 'MS_SEARCH_ACCESS_DENIED' ? 40000 : 10000;
          queue.push({row, retryAt:performance.now() + delay});
          audit.second_retry_queued = true;
          audit.second_retry_delay_ms = delay;
        } else if (kind === 'status' && row.state === 'OK' && next?.state === row.state &&
                   ['OK_FILING_IDENTITY_REVIEW','OK_FILING_PERIOD_REVIEW','OK_CERTIFICATE_READ_INCOMPLETE'].includes(next.reason_code) && next.comments &&
                   /^\d{9}$/.test(digits(row.ein)) && digits(row.ein) === digits(next.ein) &&
                   !job.signal.aborted && contains(row)) {
          // Preserve the original evidence. The completed retry identified
          // specific filings, which is a more useful handoff than a timeout.
          const review = next.reason_code === 'OK_FILING_IDENTITY_REVIEW' && next.identity_review;
          commit(row, {...row, reason_code:next.reason_code, status_reason:next.reason_code,
            ...(review?.token && review.candidates?.length ? {identity_review:review} : {}),
            comments:next.comments, source_note:next.comments, raw_status_text:next.comments,
            ...(history(next) ? {search_history_url:next.search_history_url,evidence_bundle_url:next.evidence_bundle_url} : {}),
            ...(snapshot(next) ? {evidence_url:next.evidence_url,evidence_capture:next.evidence_capture} : {}),
            ...(['OK_CERTIFICATE_READ_INCOMPLETE','OK_FILING_PERIOD_REVIEW'].includes(next.reason_code) && next.source_url ?
              {source_url:next.source_url,matched_registry_identifier:next.matched_registry_identifier,
               matched_registry_name:next.matched_registry_name} : {})});
          if (review?.token && review.candidates?.length) outcome = 'identity_review';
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
    whenSettled() { return active?.done; },
    isRetrying(row) { return !!row && active?.lanes.get(row)?.row === row; },
    retryRow(row, manualLookup) {
      if (manualInFlight.has(row)) return manualInFlight.get(row);
      if (!contains(row)) return;
      const lane = active?.lanes.get(row);
      if (lane && !lane.signal.aborted) return lane.done;
      const promise = Promise.resolve().then(manualLookup).finally(() => manualInFlight.delete(row));
      manualInFlight.set(row, promise);
      return promise;
    },
    start(rows, context) {
      if (active || !rows.some(plan)) return;
      const batch = {lanes:new Map(), messages:new Map()};
      active = batch;
      // The state adapters retain their ordinary connector admission limits.
      // Each row can commit its result independently while another state waits.
      const tasks = [];
      for (const row of rows) {
        if (!plan(row) || batch.lanes.has(row)) continue;
        const controller = new AbortController();
        const lane = {controller, signal:controller.signal, queue:[{row}], display(message) {
          batch.messages.set(row, message);
          display([...batch.messages.values()].join(' '));
        }};
        batch.lanes.set(row, lane);
        lane.done = run(context, lane).finally(() => {
          batch.lanes.delete(row);
          batch.messages.delete(row);
          display([...batch.messages.values()].join(' '));
        });
        tasks.push(lane.done);
      }
      batch.done = Promise.allSettled(tasks).finally(() => {
        if (active === batch) { active = undefined; display(''); }
      });
      return batch.done;
    },
    async reviewRow(row, decision, action) {
      const lane = active?.lanes.get(row);
      if (lane) {
        lane.stopReason = 'identity review: ' + decision + ' (' + row.state + ')';
        lane.controller.abort();
        await lane.done;
      }
      if (contains(row)) return action();
    },
    stop(reason = "stopped") {
      if (!active) return;
      for (const lane of active.lanes.values()) {
        if (!lane.signal.aborted) {
          lane.stopReason = reason;
          lane.controller.abort();
        }
      }
      return active.done;
    }
  };
}
