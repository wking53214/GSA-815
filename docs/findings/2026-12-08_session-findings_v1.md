# Findings from the 2026-12-08 session (v1)

Facts only. Each fact is tagged: checked (confirmed in the repo or file), inspected (read, not run), his statement (said by William N. King), or note only. Source: a working session of William N. King with Claude. Nothing here is a plan or a recommendation.

Scope: the iceberg/ folder. Commit inspected: 5ca5cdc (an earlier look was at 6f610c0).

- The pasted Iceberg single-file snapshot (2026-12-08) included staffing and routing past the ACD door. (checked against the pasted text at the time; the paste is no longer available to compare)
- William's recorded rule: staffing was removed, and scope ends at the ACD door. (his statement)
- The staffing engine is removed in the repo. The scorecard lists it as "removed by design", and the archive note and the learning engine's notes say Iceberg's goal ends at the ACD door. (inspected)
- Leftovers that still mention staffing: the queue-state file (a staffing number and a way to change it); the shared models file (imports the deleted staffing engine; the archive note says nothing that runs imports it); the replay runner (a staffing step that calls a staffing part). (inspected, not run)
- No file outside the replay runner's own was found importing it. (inspected)
- The scorecard lists the orphaned queue-stress file with its delete-or-keep decision still open. (inspected)
