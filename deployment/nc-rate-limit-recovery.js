// This pause belongs to the original signed lookup and is cancellable.
// It is product backoff, not an asserted NC rate-limit interval.
async function waitNcRateLimitRecovery(state, registryState, signal, deadline, onProgress) {
  if (registryState !== 'NC' || state.recovery?.reason !== 'NY_CONNECTOR_NC_RATE_LIMITED') return;
  if (state.recovery.action !== 'fresh_browser' || state.recovery.attempt !== 1 ||
      state.recovery.pause_ms !== 30000 || deadline - Date.now() <= 30000)
    throw Error('Invalid North Carolina recovery allowance');
  signal?.throwIfAborted();
  onProgress?.('North Carolina: pausing briefly, then automatically resuming the unfinished search.');
  signal?.throwIfAborted();
  await new Promise((resolve, reject) => {
    const aborted = () => { clearTimeout(timer); signal?.removeEventListener('abort', aborted); reject(signal.reason); };
    const timer = setTimeout(() => { signal?.removeEventListener('abort', aborted); resolve(); }, 30000);
    signal?.addEventListener('abort', aborted, {once:true});
  });
  signal?.throwIfAborted();
  if (Date.now() >= deadline) throw Error('North Carolina recovery deadline expired');
}
