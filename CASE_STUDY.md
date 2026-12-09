# CarePath: Catching missing paperwork before authorization review

**The problem.** A coordinator preparing an authorization packet needs to see what is missing, who owns the next step, and whether a previous review still applies after a case changes. If that information is spread across notes and spreadsheets, a packet can look ready when it isn't.

**What I built.** CarePath is a synthetic-data prototype for the administrative side of authorization. A worklist brings together supporting-record status, follow-up tasks, and recorded payer updates. A readiness workflow prepares a checklist for a human reviewer. If the underlying case or checklist changes after preparation, the old review cannot be accepted as current.

**What the demo shows.** Open a synthetic case with missing paperwork and show why it isn't ready. Update the checklist, prepare it for review, then change a checklist item to show that the earlier snapshot is stale. Run the readiness check again and review the updated snapshot.

**What I verified.** The December 9 project check recorded 15 passing tests, a successful frontend build, and browser checks of the core screens. The prototype does not verify document contents, make coverage decisions, submit requests to payers, or handle real patient data. Its FHIR export is a generic collection for local review, not a validated prior-authorization submission.

## Upwork portfolio copy

I built an administrative workflow prototype that helps authorization coordinators see which records are missing and whether a case is ready for human review. The demo uses synthetic cases to show a missing item, a checklist update, and a safeguard that requires a new review when the records change. It does not make clinical or coverage decisions or connect to a payer.

**Screenshot to capture:** The checklist with a missing item and the related follow-up action, using a synthetic case only.
