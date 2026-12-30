# Oklahoma completed-search history overflow

On December 29, 2026, the current staging validation's organization 16,
Community Food Bank of New Jersey (22-2423882), completed three native searches
but had no search-history link after first pass or automatic recovery. A separate
Oklahoma-only diagnostic reproduced this behavior. Its normal Chrome Network
HAR is preserved privately in the local QA evidence, outside this repository.

`reported.json` retains that diagnostic's original connector outcome: 95 native
pages and 1,391 rows (500 / 391 / 500). No source row, name, identifier, native
page order, pagination signal or observation time was substituted. The decoded
request scope's session owner is replaced with an explicit offline owner; the
signature, credentials and request headers are omitted. This is an extracted,
sanitized regression fixture, not the original HAR bytes. Its provenance includes
the retained original HAR's SHA-256. Retries of this organization add no distinct
organization credit.

Prior build 2e71b388 produced a 265,001-byte history, or 235,981 bytes after
removing optional row summaries. Both exceed the unchanged 150,000-byte bound.
The candidate stores each already-validated native page chain in
`result_pages_archive`: UTF-8 JSON, compressed with zlib and encoded as base64,
with its uncompressed byte length and SHA-256. Decoding restores every original
page and row exactly. Nothing changes the completed-search decision or the
existing customer-facing names-searched PDF policy.

`testing/test_ok_large_page_history.py` establishes the original failure and
candidate success through the master, signed public finish and PDF export,
round-trips this full page proof and three independently captured smaller plans,
and rejects missing, changed or unfinished pages before archive serialization.
Those smaller plans are existing owners, not additional invented cases. The
reported case is one real overflow example; supplemental malformed-page controls
are synthetic and receive no organization credit. Local replay does not establish
fresh registry availability, live speed, or independent status accuracy.
