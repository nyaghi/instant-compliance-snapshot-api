# Oklahoma direct former-name regression

`source-cases.json` contains extracts from three independently captured official
Oklahoma searches and their selected filing detail pages on December 27, 2026.
Each extract retains its original search/detail paths and SHA-256 provenance.
Names, filing numbers and name-history entries are unchanged source values.

Mental Health America reproduced the actual post-ACB product failure: its exact
former-name result opens the same filing under a different legal name in use.
Earthjustice supplies a second independent legal-name history. The historical
Cerebral Palsy research filing is an adverse related-entity control, not proof
that it belongs to Cerebral Palsy Foundation. No EIN is invented for that record.

The worker regression runs the actual staged worker with these captured source
messages and verifies cleanup. The backend regression verifies the same source
binding, certificate-name handoff and rejection of conflicting EINs. Mutated
IDs, URLs, names, missing histories and conflicting current names are supplemental
adverse controls; they are not additional organizations or fresh live checks.

The complete raw HTML and independent DOM-parser replay are retained in the
provenance directory. The separate 102-organization qualification uses each
organization's original source queries, records, documents and identity sources;
these three field regressions do not inflate that organization count.
