/* Reuse the existing OK recovery policy after its source attempt has closed.
 * Other states can finish while OK uses its existing bounded recovery attempts.
 */
async function recoverOklahomaInRun({first,lookup,signal,trace,statusLabel,historyOnly,display}) {
  if (typeof createPostRunRecovery !== 'function' || first?.state !== 'OK' || first.success !== false ||
      first.confirmation_required || first.identity_review?.candidates?.length || first.identity_review_decision ||
      first.ok_automatic_recovery?.schema === 1 || signal?.aborted) return first;
  let row=first,attempted=false,audit;
  const recovery=createPostRunRecovery({
    contains:current=>current===row,
    commit:(_,next)=>{row=next;},historyOnly,statusLabel,
    rowBusy(){},display:message=>display?.(message),observe:event=>{audit=event;},
    lookup:async(current,context,retrySignal,finalStatusRetry)=>{
      signal?.throwIfAborted();attempted=true;
      return lookup(current,signal?AbortSignal.any([signal,retrySignal]):retrySignal,finalStatusRetry);
    }
  });
  const cancel=()=>recovery.stop('main run stopped');
  signal?.addEventListener('abort',cancel,{once:true});
  try {
    trace?.('Oklahoma first pass before recovery',{state:'OK',status:first.status,reason_code:first.reason_code});
    await recovery.start([first],{});
    signal?.throwIfAborted();
    if (!attempted) return first;
    trace?.('Oklahoma in-run recovery',{state:'OK',...audit});
    return {...row,ok_automatic_recovery:{schema:1,phase:'complete',placement:'during-main-run',
      first_status:first.status,first_reason:first.reason_code,attempts:audit?.attempts||[],outcome:audit?.outcome||'unresolved'}};
  } finally {signal?.removeEventListener('abort',cancel);}
}
