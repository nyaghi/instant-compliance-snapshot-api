Oklahoma completed-search history storage

Community Food Bank of New Jersey completed three searches with 1,391 rows on 95
native pages, but the history exceeded the existing 150 KB limit. Its first pass,
automatic recovery and separate diagnostic all returned a negative without the
names-searched evidence. Local replay establishes 265,001 bytes before optional
summaries were removed and 235,981 bytes afterward.

Store the already-validated full native page chains losslessly as zlib/base64,
with their uncompressed length and SHA-256. The reported history is 71,805 bytes;
every page, row, identifier, order and observation time round-trips unchanged.
The 150 KB bound, query plan, source acquisition, completion checks, identity and
status rules, recovery policy, frontend and 0.6.162 connector remain unchanged.
This is a backend patch within 29.2ACY, distinguished by its exact deployment
commit.

Local qualification: 101 distinct independently evidenced owners: 81 usable
originals, 16 independently captured supplements and 4 complete native plans
totaling 171 pages. The 22 blocked/partial controls are excluded. One real history
exceeded the prior storage bound; the other three independent page chains cover
the same archive format at smaller volumes. Original acquisition/parser evidence,
master interpretation, original evidence preservation, signed finish, client and
automatic-recovery behavior are replayed. The four complete negatives publish
their evidence on the first result and require one lookup in the assembled client.
Malformed or unfinished chains remain rejected. These are offline replays with
explicit transport/authentication/clock seams, rather than fresh speed or accuracy
measurements.

The initial 34-test regression run preserved 33 passes and one failing obsolete
synthetic fixture that omitted the real registry's native Cancel control. Adding
that control from the preserved source contract changes no assertion or runtime
collector; the failed control and the other affected empty-result guardrail pass
targeted rechecks. Two local certificate replays exhausted their unchanged
interpretation allowance under concurrent OCR and passed sequential cold rechecks;
the initial failures remain saved.

Live cohort: 16 of 30 first passes are preserved. Organizations 1–4 covered all 38
states; 5–30 cover DC, OK, KS, NH, KY, HI, ME. Stage the exact backend patch, recheck
organization 16's Oklahoma history, then resume 17–30. Fresh deployment verification
and browser rechecks remain pending at local qualification. Production is outside
this change.
