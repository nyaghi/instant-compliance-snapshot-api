/* Public search evidence only. No cookies, credentials, or verification tokens. */
(() => {
  "use strict";
  const STAGING = "https://staging.compliance-express.com";
  // Only the isolated trial packager may populate this exact HTTPS origin.
  // The installed/staging connector retains no final-four capability.
  const TRIAL_ORIGIN = "https://charityclarity-final-four-29-2.onrender.com";
  const APP_ORIGINS = Object.freeze([TRIAL_ORIGIN]);
  function allowedOrigin(origin) { return APP_ORIGINS.includes(origin); }
  function registryAllowed(state, origin) {
    if (origin !== TRIAL_ORIGIN) return false;
    if (["AL", "NC", "NV", "TN", "NM", "MS", "ND"].includes(state)) return !!TRIAL_ORIGIN && origin === TRIAL_ORIGIN;
    if (["IL", "GA"].includes(state)) return origin === STAGING || (!!TRIAL_ORIGIN && origin === TRIAL_ORIGIN);
    return state === "NY" && allowedOrigin(origin);
  }
  const NY = "https://charities-search.ag.ny.gov";
  const FIELDS = ["ein", "orgName", "orgID", "regtype", "city", "state"];
  function validId(value) { return typeof value === "string" && /^[a-zA-Z0-9_-]{16,80}$/.test(value); }
  function validQuery(value) {
    if (value?.state === 'ND') {
      const keys = Object.keys(value).sort().join(',');
      return !!TRIAL_ORIGIN && typeof value.name === 'string' && value.name.trim().length > 0 && value.name.length <= 500 &&
        (value.operation === 'search' && keys === 'name,operation,state' ||
         value.operation === 'detail' && keys === 'identifier,name,operation,state' && /^[0-9]{10}$/.test(value.identifier));
    }
    if(value?.state==='MS') {
      if(!TRIAL_ORIGIN)return false;
      const keys=Object.keys(value).sort().join(',');
      return value.operation==='search'&&keys==='name,operation,state'
        &&typeof value.name==='string'&&value.name.trim().length>0&&value.name.length<=500
        || value.operation==='detail'&&keys==='identifier,operation,state'
        &&typeof value.identifier==='string'&&/^\d{5,15}$/.test(value.identifier);
    }
    if(value?.state==='NM') {
      if(!TRIAL_ORIGIN)return false;
      const keys=Object.keys(value).sort().join(',');
      return value.operation==='search'&&keys==='ein,name,operation,state'&&/^[0-9]{9}$/.test(value.ein)
        && value.ein!=='000000000'&&typeof value.name==='string'&&value.name.length<=500
        || value.operation==='detail'&&keys==='identifier,name,operation,state'&&/^[0-9]{9}$/.test(value.identifier)
        &&value.identifier!=='000000000'&&typeof value.name==='string'&&value.name.trim().length>0&&value.name.length<=500;
    }
    if (["AL", "NC", "NV", "TN"].includes(value?.state)) {
      const keys = Object.keys(value).sort().join(",");
      if (value.operation === "search") {
        if (TRIAL_ORIGIN && value.state === "TN" && keys === "identifier,operation,state")
          return typeof value.identifier === "string" && /^CO[0-9]+$/.test(value.identifier);
        const ordinary = keys === "name,operation,state";
        const ncMode = !!TRIAL_ORIGIN && value.state === "NC"
          && keys === "name,operation,search_mode,state"
          && ["ALL_WORDS", "EXACT_MATCH"].includes(value.search_mode);
        const narrowed = !!TRIAL_ORIGIN && value.state === "NV" && keys === "exact_above,name,operation,state" && value.exact_above === 20;
        const verification = !!TRIAL_ORIGIN && value.state === "AL" && keys === "name,operation,state,verification"
          && value.verification && Object.keys(value.verification).sort().join(',') === 'code,id'
          && /^[A-Z0-9]{5,6}$/.test(value.verification.code) && validId(value.verification.id);
        return (ordinary || ncMode || verification || narrowed) && typeof value.name === "string" && value.name.trim().length > 0 && value.name.length <= 500;
      }
      if (value.state === "AL") return false;
      if (value.state === "NC") return value.operation === "detail" && (keys === "identifier,operation,state,url"
        || !!TRIAL_ORIGIN && keys==='history,identifier,operation,state,url' && ['profile','selected'].includes(value.history))
        && (value.history!=='selected'||/^(SL|EX)\d+$/.test(value.identifier||''))
        && typeof value.identifier === "string" && typeof value.url === "string"
        && /^https:\/\/www\.sosnc\.gov\/online_services\/search\/charities_profile\/\d+$/.test(value.url)
        && (/^(SL|EX)\d+$/.test(value.identifier) || !!TRIAL_ORIGIN && /^NCAPP-\d+$/.test(value.identifier)
          && value.url==='https://www.sosnc.gov/online_services/search/charities_profile/'+value.identifier.slice(6));
      return value.operation === "detail" && keys === "identifier,operation,state" && typeof value.identifier === "string"
        && (value.state === "NV" ? /^(?:NV\d+|(?:NR|C)\d{8}-\d+)$/.test(value.identifier)
          || !!TRIAL_ORIGIN && /^E\d{7,14}-\d$/.test(value.identifier) : /^CO\d+$/.test(value.identifier));
    }
    if (value?.state === "IL" || value?.state === "GA") {
      const keys = Object.keys(value).sort().join(",");
      if (keys === "ein,state") return value.state === "IL" && typeof value.ein === "string" && /^[0-9]{9}$/.test(value.ein) && value.ein !== "000000000";
      if (keys === "orgName,state") return typeof value.orgName === "string" && value.orgName.trim().length > 0 && value.orgName.length <= 500;
      if (keys === "identifier,state") return value.state === "IL" && /^\d{8}$/.test(value.identifier);
      if (keys === "detail_key,identifier,record_location,record_name,state") return value.state === "GA" && ["", "EXEMPT"].includes(value.identifier)
        && /^[a-f0-9-]{36}$/.test(value.detail_key) && typeof value.record_name === "string" && value.record_name.trim().length > 0 && value.record_name.length <= 500
        && typeof value.record_location === "string" && value.record_location.length <= 1000;
      return keys === "detail_key,identifier,state" && value.state === "GA" && /^CH\d+$/.test(value.identifier) && /^[a-f0-9-]{36}$/.test(value.detail_key);
    }
    if (!value || typeof value !== "object" || Array.isArray(value) || Object.keys(value).length !== 1) return false;
    if (Object.hasOwn(value, "ein")) return typeof value.ein === "string" && /^[0-9]{9}$/.test(value.ein) && value.ein !== "000000000";
    if (Object.hasOwn(value, "orgID")) return typeof value.orgID === "string" && /^[0-9]{2}-[0-9]{2}-[0-9]{2}$/.test(value.orgID);
    return Object.hasOwn(value, "orgName") && typeof value.orgName === "string" && value.orgName.trim().length > 0 && value.orgName.length <= 500;
  }
  function sameQuery(actual, expected) {
    return validQuery(expected) && actual && Object.keys(actual).length === Object.keys(expected).length &&
      Object.entries(expected).every(([key, value]) => key === 'verification'
        ? actual[key]?.id === value.id && actual[key]?.code === value.code : actual[key] === value);
  }
  function publicRequest(raw) {
    let url;
    try { url = new URL(raw, NY); } catch { return null; }
    if (url.origin !== "https://charities-search-api.ag.ny.gov") return null;
    if (url.pathname === "/api/recaptcha/verify") return { kind: "verify" };
    if (url.pathname === "/api/FileNet/RegistryDetail") {
      if ([...url.searchParams.keys()].some(key => !["orgID", "token"].includes(key) || url.searchParams.getAll(key).length !== 1)) return null;
      const query = { orgID: url.searchParams.get("orgID") };
      return validQuery(query) ? { kind: "detail", query } : null;
    }
    if (url.pathname !== "/api/FileNet/RegistrySearch") return null;
    // Unknown filters or pagination could hide a qualifying record.
    for (const key of url.searchParams.keys()) {
      if (![...FIELDS, "token"].includes(key) || url.searchParams.getAll(key).length !== 1) return null;
    }
    const query = {};
    for (const key of FIELDS) {
      const values = url.searchParams.getAll(key);
      if (values.length > 1) return null;
      if (values[0]) query[key] = key === "ein" && /^[0-9]{2}-?[0-9]{7}$/.test(values[0]) ? values[0].replace("-", "") : values[0];
    }
    return { kind: "search", query };
  }
  // BEGIN NY_DIAGNOSTICS: shared export boundary, also embedded in lab frontend.
  function nyDiagnostics(entries) {
    if (!Array.isArray(entries)) return [];
    return entries.slice(-32).filter(e => e && ["verify","search","detail"].includes(e.stage)
      && ["click","response","network_error","timeout","reuse"].includes(e.event)).map(e => ({
        stage:e.stage,event:e.event,
        elapsed_ms:Number.isFinite(e.elapsed_ms)?Math.max(0,Math.min(300000,Math.round(e.elapsed_ms))):0,
        http_status:Number.isInteger(e.http_status)&&e.http_status>=0&&e.http_status<=599?e.http_status:null,
        verified:typeof e.verified === "boolean"?e.verified:null,
        payload_type:["object","non_json","other"].includes(e.payload_type)?e.payload_type:"other",
        error_codes:Array.isArray(e.error_codes)?e.error_codes.filter(c => ["missing-input-secret","invalid-input-secret","missing-input-response","invalid-input-response","bad-request","timeout-or-duplicate","browser-error"].includes(c)).slice(0,8):[],
        visibility:["visible","hidden"].includes(e.visibility)?e.visibility:"unknown"
      }));
  }
  // END NY_DIAGNOSTICS
  function publicResponse(request, status, payload) {
    if (request.kind === "verify") return { kind: "verify", http_status: status, verified: payload?.verified === true };
    if (request.kind === "detail") {
      const data = payload?.data;
      const exempt = [data?.regType, data?.regStatute].some(value => typeof value === "string" && value.trim().toUpperCase() === "EXEMPT");
      if (status !== 200 || payload?.success !== true || payload?.statusCode !== 200 || !data || Array.isArray(data) ||
          data.orgID !== request.query.orgID || typeof data.orgName !== "string" || !data.orgName.trim() || data.orgName.length > 500 ||
          !Object.hasOwn(data, "ein") || (data.ein !== null && typeof data.ein !== "string") ||
          (data.ein && !/^[0-9]{2}-?[0-9]{7}$/.test(data.ein)) ||
          (!(exempt && data.documents === undefined) && (!data.documents || typeof data.documents !== "object" || Array.isArray(data.documents) || Object.keys(data.documents).length > 20))) throw new Error("NY_CONNECTOR_DETAIL_INCOMPLETE");
      const detail = {};
      for (const key of ["orgID", "orgName", "ein", "regType", "regStatute", "address", "city", "state", "zip", "status", "registrationStatus", "orgStatus"]) {
        if (!Object.hasOwn(data, key)) continue;
        if (data[key] !== null && (typeof data[key] !== "string" || data[key].length > 1000)) throw new Error("NY_CONNECTOR_DETAIL_INCOMPLETE");
        detail[key] = key === "ein" && data[key] === null ? "" : data[key];
      }
      if (exempt && data.documents === undefined) return { kind: "detail", query: request.query, http_status: status, success: true, statusCode: 200, detail };
      detail.documents = Object.create(null); let count = 0;
      for (const [category, entries] of Object.entries(data.documents)) {
        if (category.length > 200 || !Array.isArray(entries) || (count += entries.length) > 1000) throw new Error("NY_CONNECTOR_DETAIL_INCOMPLETE");
        detail.documents[category] = entries.map(entry => {
          if (!entry || typeof entry !== "object" || Array.isArray(entry)) throw new Error("NY_CONNECTOR_DETAIL_INCOMPLETE");
          const dates = {};
          for (const key of ["fiscalYearEnd", "received"]) if (Object.hasOwn(entry, key)) {
            if (entry[key] !== null && (typeof entry[key] !== "string" || entry[key].length > 100)) throw new Error("NY_CONNECTOR_DETAIL_INCOMPLETE");
            dates[key] = entry[key];
          }
          return dates;
        });
      }
      return { kind: "detail", query: request.query, http_status: status, success: true, statusCode: 200, detail };
    }
    const rows = payload?.data;
    if (status !== 200) throw new Error("NY_CONNECTOR_SEARCH_HTTP_ERROR");
    if (payload?.success !== true || payload?.statusCode !== 200) throw new Error("NY_CONNECTOR_SEARCH_UNSUCCESSFUL");
    if (!Array.isArray(rows) || rows.length > 1000) throw new Error("NY_CONNECTOR_SEARCH_ROWS_INVALID");
    return { kind: "search", query: request.query, http_status: status,
      success: payload?.success === true, statusCode: payload?.statusCode,
      rows: rows.map(row => {
        if (!row || typeof row.orgID !== "string" || !/^[A-Za-z0-9][A-Za-z0-9-]{0,31}$/.test(row.orgID) ||
          typeof row.orgName !== "string" || !row.orgName.trim() || row.orgName.length > 500) throw new Error("NY_CONNECTOR_SEARCH_IDENTITY_INVALID");
        if (!Object.hasOwn(row, "ein")) throw new Error("NY_CONNECTOR_SEARCH_EIN_MISSING");
        // NY uses null in some search rows but an empty string in the detail.
        // Preserve the row; the master still confirms its name and detail ID.
        const ein = row.ein === null ? "" : row.ein;
        if (typeof ein !== "string") throw new Error("NY_CONNECTOR_SEARCH_EIN_TYPE");
        // Keep a bounded public EIN value for the master to judge alongside
        // the requested identity. One unrelated legacy row must not abort a
        // complete search, but a possible match must still fail closed there.
        if (ein.length > 100 || /[\u0000-\u001f\u007f]/.test(ein)) throw new Error("NY_CONNECTOR_SEARCH_EIN_FORMAT");
        return { orgID: row.orgID, orgName: row.orgName, ein };
      }) };
  }
  globalThis.CCNYProtocol = Object.freeze({ STAGING, TRIAL_ORIGIN, APP_ORIGINS, allowedOrigin, registryAllowed, NY, validId, validQuery, sameQuery, publicRequest, publicResponse, nyDiagnostics });
})();
