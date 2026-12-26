# Registry source baselines

Keep dated source records so a portal change can be compared with a previously
verified contract. A successful home page is not a working registry search.

For each state, preserve the original search and selected detail HTML, native
screenshots or original PDFs, structured responses, submitted query and filters,
pagination/completion signals, selected record identifiers, public navigation
paths and capture time. Retain file hashes and the build that consumed them.
Use public records only. Keep session credentials, request-verification tokens
and opaque session configuration out of committed fixtures and public reports.

Store immutable original captures with the local QA evidence. Commit a small
provenance manifest and safe, source-backed regression fixtures when repairing
the corresponding source contract. Label extracted/sanitized fixtures as such;
never describe them as the original bytes or replace an earlier capture.

At an incident, compare acquisition, response fields, record selection, detail
navigation and evidence capture against the last verified baseline before
changing code. Preserve both the old and new contract, plus a failing prior-build
replay and a passing candidate replay. Unexpected schemas remain inconclusive;
they must not silently become completed negatives.

New Jersey's December 26, 2026 baseline is the first contract catalog entry in
this repair. Existing per-run evidence for other states remains available, but
their complete contract baselines have not yet been cataloged or reviewed.
This document does not claim automatic monitoring or coverage for all 38 states.

## Coverage index and update procedure

`docs/registry-source-baselines/catalog.json` tracks every supported state,
the last verified capture, its provenance manifest and known changes. A
`not_cataloged` entry is a coverage gap, not proof of source availability.

When a state path is next verified or repaired, catalog the working search and
detail evidence before closing that work. Add a new dated capture; retain the
previous version and record the first observation of a change separately from
its unknown actual onset. Compare form controls, response field names/types,
query completion and pagination, record navigation, status/date labels and
evidence readability. Dynamic tokens, timestamps and ordinary record updates
can change whole-file hashes without a portal-format change; hashes establish
file integrity and must not alone establish a source defect.

A detected structural change needs a short before/after record and a
source-backed regression. Do not mark a new baseline verified solely because
the home page loads. There is no scheduled monitor or automatic alert configured.

For capture qualification, check complete visible critical values before and after
the image: names, full EIN/registration identifiers, selected status and relevant
dates. Preserve first failed captures. DOM completeness, file integrity and
non-overlap are separate checks from readable text fit. If a source control clips
a value, size only that existing control without changing its text, preserve the
unadjusted source, and validate the resulting native pixels.
