/* Permanent staging only. No storage of credentials between tabs or reloads. */
(() => {
  const originalFetch = window.fetch.bind(window);
  let session = null;
  const required = () => {
    session = null;
    window.dispatchEvent(new Event('cc-staging-sign-in-required'));
  };
  window.CCStagingAccess = {
    async verify(email, passcode) {
      session = null;
      const response = await originalFetch('/api/staging-access', {
        method: 'POST', cache: 'no-store', redirect: 'error', credentials: 'same-origin',
        headers: {Authorization: 'Bearer ' + passcode, 'X-CC-Staging-Email': email},
        signal: AbortSignal.timeout(8000)
      });
      if (response.status === 403) return false;
      if (!response.ok || (await response.json()).verified !== true) {
        throw new Error('Staging access verification unavailable');
      }
      session = {email, passcode};
      return true;
    },
    matches(email, passcode) {
      return !!session && session.email === email && session.passcode === passcode;
    },
    required
  };
  window.fetch = async (...args) => {
    const startedWith = session;
    const response = await originalFetch(...args);
    if (startedWith && startedWith === session && response.status === 403 &&
        response.headers.get('X-CC-Staging-Access') === 'required' &&
        new URL(response.url).origin === location.origin) required();
    return response;
  };
})();
