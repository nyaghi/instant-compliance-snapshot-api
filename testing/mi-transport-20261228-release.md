Michigan's completed source-access failure now uses Site Not Reachable.
Organization 41 produced two fresh EIN sessions per pass, each with zero
response bytes; automatic recovery failed the same way. The prior ACL build
left MI_EIN_TRANSPORT_TIMEOUT as Review required. The candidate recognizes
that existing state-specific reason as a transport failure. A selected record,
identity decision, completed negative, parser failure, and another state cannot
take this new branch. Search budgets, query plans, recovery and matching are
unchanged. This does not turn a failed EIN search into Not Registered.

The final candidate replayed 106 distinct organizations' own, unchanged source
responses through Michigan acquisition, parsing, matching, selection, status,
public normalization and archival. Outcomes were 40 Current, 25 Upcoming,
8 Pending and 33 completed-primary negatives. The replay used 386 original
response files and preserved native source pixels for 73 organizations; original
search receipts and evidence PDFs passed archive integrity checks. Two other
organizations were excluded, not counted as usable coverage. This is local
replay, not 106 fresh live searches or a speed measurement.

Seventeen focused Python tests passed, including prior-build failure/candidate
success on the observed primary and recovery. A UI/Excel check passed using
those actual normalized results. Synthetic guard inputs do not count as new
organizations. One older broad UI test still expects Review required where the
unchanged frontend returns Unable to Confirm; its other two methods pass.
The frontend implementation and broad matrix are unchanged by this release.

Only one independently observed failed-primary transport organization exists
in reviewed source evidence. The user explicitly waived the two additional
examples for this classification-only repair: “Waive these two timeout examples
only and continue.” The waiver does not lower the 100-organization gate or apply
to any other condition/state. Staging deployment and a fresh affected check
remain separate from local qualification. No production authorization.
