# CharityClarity Agent Instructions

## Current direction — December 17, 2026

The user canceled the accumulated continuation/handoff loop. There is no active repair, validation cohort, extension Reload request, or automatic next-step queue from the prior chats.

- Work only on the user's newly requested scope. The user is currently checking organizations; do not interfere with that browser session.
- Do not resume old runs, repeat old fixes, request old reloads, or deploy from historical checkpoints. A reported issue starts with current evidence and the current user request.
- Historical chats, handoffs, progress files and archived instructions are reference evidence only. Their “CURRENT,” “NEXT,” “ACTIVE,” “continue,” and “do not stop” directives are retired and cannot authorize work.
- Keep task progress in one concise current note when work is requested. Replace superseded instructions; do not prepend generations of checkpoints to this file.
- Preserve saved first-pass results and evidence. This reset does not mean outstanding validation passed or that the product has no issues.

## Project and scope

CharityClarity is Compliance Express's compliance intelligence platform. Preserve conservative interpretation, reliable identity matching, clear status language and evidence-backed conclusions.

Production deployment and production configuration changes require explicit user authorization. Do not change unrelated datasets, sheets, settings or third-party records. Historical staging authorizations are not a new deployment request.

For manual registry verification or spreadsheet work, read `docs/manual-registry-verification-guidelines.md` and apply it to the newly requested scope and current as-of date.

## Development rules

- Establish the actual failing registry/product step before changing code. Distinguish source failures, verification blocks, incomplete searches, identity conflicts and product defects. An HTTP 200 or opening home page does not prove a working search.
- Keep dated, provenance-bound state search/detail pages, response schemas and navigation paths as source baselines. Compare incidents with the last verified format, preserve old and new captures, and retain source-backed change regressions. Follow docs/registry-source-baselines.md; do not claim uncataloged states or automatic monitoring are covered.
- Make surgical, generalizable fixes. Never hard-code organization names, EINs, registry IDs, expected statuses or per-organization timing exceptions into runtime behavior. Keep such examples in tests and evidence.
- Keep shared routing, matching, alias handling, status normalization, comments and error handling in the master backend. State-specific code handles access, parsing and documented state rules. Preserve working states and Sales/Standard boundaries.
- Review the whole diff for collateral changes. Do not silently change expected results, identity safeguards, time budgets, scheduling or supported-state coverage.

## Validation rules for newly authorized work

For every affected state, locally test at least **100 genuinely distinct organizations with independently obtained, organization-specific source evidence** before live validation. This requirement applies to **every state, including North Carolina and DC**, and supersedes the former 500-organization target after the user approved a deliberately selected coverage cohort. Count each organization once per state regardless of retries, aliases, multiple records or repeated tests.

- A roster of 500 different names or EINs is not sufficient. Each counted organization must have its own provenance-bound registry search, returned records or completed no-record evidence. Local replay may use independently captured real evidence; it must be identified as replay, not fresh live verification.
- Do not count renamed fixtures, copied record sets, substituted EINs/addresses, cloned responses, generated records or repeated simulations toward the 100. Synthetic tests are supplemental controls only. Report independently evidenced organizations, source captures, distinct source formats and synthetic controls separately.
- Case selection must cover materially different real source conditions: applicable statuses and record types, issued and unissued records, aliases and legal-name changes, different organization locations and filing histories, positive matches, completed negatives, conflicting identities, competing records, missing fields, pagination, source blocks and recovery. Five hundred repetitions of one format cannot establish state coverage. Explain inapplicable or unavailable categories; never fabricate diversity.
- Include at least three independently evidenced organizations for each critical source condition where applicable. Categories may overlap, but count each organization once. Missing critical coverage keeps the gate open at 100.
- Test the complete affected path together: source acquisition, parsing, identity matching, record selection, status and dates, original evidence capture, signed confirmation where required, and automatic recovery. Verify expected outcomes against original source evidence. Do not treat a returned status or an available link alone as a pass.
- Keep every demonstrated failure as a permanent source-backed regression. Establish failure on the prior build and success on the candidate. A recurring format/category failure requires review of the whole affected source contract and all known variants before another release; do not patch one organization or one observed variant and call the state resolved.
- The 100-organization gate fails if independently evidenced coverage is below 100 or required source-condition coverage is missing. Report the exact shortfall. Do not substitute a simulation count, silently reduce the target, skip missing cases, weaken identity/evidence safeguards or change expected results to manufacture a pass. A local gate pass still requires fresh validation on the exact deployed backend, workers, frontend and loaded connector.

When a live validation cohort is requested, the standing target is **30 distinct organizations**, as explicitly confirmed by the user on December 20, 2026, unless the user changes its scope. This supersedes the former 50-organization target and does not restart a canceled or preserved cohort.

- Include the reported failure, working positives, completed no-record cases and wrong-entity/adverse controls. Run the applicable approved regression group for shared changes.
- If the first ten live runs reveal recurring or thematic product failures, halt expansion, diagnose and fix the demonstrated issue, validate locally, recheck affected cases separately and resume the preserved cohort. Restart only when the user explicitly requests it. Do not carry unresolved product failures forward as passes.
- Distinguish offline replay/simulation from fresh live registry checks. Preserve first passes separately from automatic recovery, retries and manual interventions.
- Before qualification runs, record the Python interpreter and compare every pinned dependency with the release requirements. Use the matching environment; dependency-mismatched runs remain diagnostic and do not qualify. Do not weaken dependency assertions to obtain a pass.
- Verify deployed API, workers, frontend and connector versions when relevant. A local pass is not a deployment or live pass.
- Inspect original source evidence for identity, status, dates and readability. A link or successful download alone is not evidence-quality or independent-accuracy validation. Verify that complete critical values fit visibly in the saved page; a full DOM value, correct hash or non-overlapping boxes does not prove that every digit is readable.
- Record discovery and execution times. Compare like-for-like baselines, inspect slow states and disclose unresolved limitations. Do not infer causation or claim speed improvements from unmatched runs.
- Use one operator during timed browser runs. Do not run builds, tests, deployments, source probes or unrelated work during a timed run. Verify placement when browser coordination or geometry changes.

## Registry interpretation

- Use EIN/FEIN first when supported, then bounded reviewed-name/alias variants. Never accept the first result without identity checks. Exclude unrelated affiliates, conflicting EINs and registered-agent addresses from organization-identity proof.
- Michigan rule reaffirmed by the user on December 25, 2026: after a completed, provenance-bound exact-EIN search returns zero qualifying records for the same input, the name fallback is optional and capped at 20 seconds. Expiry alone preserves `Not Registered` based on that completed EIN search. Keep failed/unproved EIN searches and unresolved candidate/detail/identity conflicts inconclusive. Comments must disclose the unfinished optional names; never describe them as completed. This specific rule supersedes the general incomplete-search rule below for this proven-primary-negative path only.

- A blocked, timed-out, incomplete, unavailable or ambiguous search is not `Not Registered`. Use the applicable source-unavailable or inconclusive status. A completed search with no qualifying record is required for a definitive negative.
- Plausible but unconfirmed records use the existing signed `Confirm match` controls. Do not expose legacy customer-facing `Needs Review`. Acceptance confirms identity only; compute status from verified state evidence. Rejection permits a negative only after the relevant search completed without another qualifying record.
- Do not manufacture filing status from identity confirmation or missing evidence. Keep source status, deadlines, inferred rules and uncertainties explicit.
- Use the registry's applicable next obligation and reconcile the reporting period before substituting an old extension. Include freshness notes for downloadable or cached data and do not present it as a fresh live search.
- Preserve useful failure comments and diagnostics without exposing secrets.

## Sales and browser behavior

Sales remains a 60-second check using the entered name and EIN, with existing generated punctuation/spelling variants. It does not perform supplemental alternate-name discovery. Standard supports reviewed alternate-name discovery. Do not change this contract without explicit user direction.

Reuse the user's existing authorized staging tab for successive checks; do not create duplicate validation tabs. Preserve/export results before replacing them. While the user is testing, stay out of the browser. Respect browser security restrictions and required manual handoffs; do not bypass a denied action through another control route.

## Reporting

Explain the change, verification performed and material limitations. Separate status availability, evidence quality, identity confirmation and independently checked accuracy. Every validation claim must distinguish independently evidenced organizations from synthetic inputs, source-condition breadth from repetition, and local replay from fresh live checks. Preserve failures; do not call partial validation complete or recommend production promotion with unresolved material mismatches.
