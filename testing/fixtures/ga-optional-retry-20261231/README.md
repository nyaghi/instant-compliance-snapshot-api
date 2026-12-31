# Georgia retry discarded an optional signed review

American Hiking Society's December 31, 2026 first pass returned an incomplete
Georgia lookup. Automatic recovery subsequently returned Upcoming Filing with
MATCH_NAME_EXACT, but the frontend retained the original failure. The shared
controller protected every incoming result containing identity candidates;
its signed-review handoff covered Nevada, DC and some Oklahoma results, but
omitted Georgia's optional review contract.

The unchanged-build focused recheck returned two real charity credentials:
CH000581, Registration Terminated, expiration October 27, 1998; and CH017558,
Active, expiration May 22, 2027. Both original native images are preserved here,
unchanged. The provenance manifest binds the saved assets and first-failure
diagnostics. The original source displays no organization address or EIN.

`test_ga_signed_retry_handoff.cjs` reconstructs minimal controller inputs from
the observed fields. Its token and card IDs are explicitly synthetic. This is
a permanent source-backed controller regression, not an original signed API
or source-acquisition replay. It contributes zero full-path gate organizations.

`replay_ga_archived_controller.cjs` separately accepts the private 100-case
cohort assembled from actual archived Georgia API outputs, each paired with
its own original registry PDF. Its simulated initial failures and replacement
tokens are labelled. These checks preserve each response's status, dates,
record selection, complete candidate set and undecided identity controls.
They do not replay original source acquisition, parsing, or signature checking.

The candidate changes Georgia's signed-review recovery handoff. Completed
status retries retain the fresh signed review and snapshots together. Evidence
recovery supports one to three undecided optional or required candidates, with
the same owner, status, source facts and complete fresh PDFs. Required legacy
exempt entries can repeat the same visible facts; their full multiplicity is
retained without treating session URLs as stable identifiers. Existing user
decisions remain protected. Source access, matching, status/date rules, capture
budgets and connector scheduling are unchanged.

`required-native-evidence-provenance.json` preserves the later complete source
workflow that exposed missing automatic PDF recovery on required identity cards.
Its correction passed twelve genuine signed Accept, Reject and Undo actions,
tracking candidate IDs as the UI reorders accepted cards. Undecided records stay
pending; a completed controlled acceptance retains its selected original PDF.
These isolated QA acceptance actions do not verify the Minnesota organization's
identity against the New York campus record. The rendered source is unchanged.

Full organization/source-path qualification and its build matrix are recorded
separately in the private QA receipts. These component and fault controls add
zero organizations to the 100-organization gate. No production deployment is
authorized by this record.
