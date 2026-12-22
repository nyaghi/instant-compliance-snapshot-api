# Mississippi reported failures — December 22, 2026

`observed-traces.json` contains five independently exported organization-specific diagnostic traces from the user's 29.2AAR runs. Workbook SHA256 values bind each trace to its preserved original. The repeated Ocean Discovery export is counted once. Original workbooks remain unchanged in the user's Downloads directory.

These are observed request/transport and recovery traces, not fabricated records. They establish submitted names, observed HTTP403 denials, collector watchdog termination, and subsequent successful or unsuccessful attempts. They do not retain the rejected HTTP response bodies or all original result rows/images. A403 alone does not establish which source component denied access.

`test_ms_partial_retry_watchdog.cjs` reproduces Farmlink's observed delayed-retry watchdog and compares routing on the exact deployed prior source with the candidate. Its eventual success response is deliberately a routing-only stub without source records, a registration status, or an empty-search assertion. This is a controlled ordering regression, not a fresh live registry check or a100-organization evidence qualification.

The100-organization end-to-end gate remains open. Neither distinct names nor repeated synthetic transport tests satisfy it. Original source acquisition/parsing, identity and record selection, dates/status, evidence, confirmation where applicable, and recovery must be checked together against independently obtained source evidence, with critical conditions represented at least three times where applicable.
