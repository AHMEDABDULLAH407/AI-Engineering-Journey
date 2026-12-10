# TaskFlow Phase 4 Quality Report

| Severity | Finding | Correction |
| --- | --- | --- |
| Critical | None confirmed. | No correction required for this severity. |
| High | None confirmed. | No correction required for this severity. |
| Medium | The built UI had no independent production runner or explicit CSP. | Serve a fixed build artifact allowlist with a loopback-only server and security headers. |
| Medium | Completing a timed task could leave an incompatible relative reminder if a subsequent edit cleared its timed deadline. | Check the reminder/deadline relationship during PATCH before committing. |
| Low | The status filter included option values in its accessible name. | Use an explicit Arabic accessible name. |
| Low | Confirmed deletion could move focus to a row that was about to disappear. | Move focus to the main region after the deletion response. |

The relative-reminder regression returned HTTP 200 before the correction. It now returns 422 and preserves the previous task, while a patch that also disables the reminder succeeds. A second regression verified that an expired undo keeps the task deleted before purge. Windows and Ubuntu each passed all 98 backend tests, pip check, and alembic check.

The backend uses transaction-scoped replay locks, mutation row locks, and statement snapshots for list counts and dashboard statistics. The PostgreSQL suite covers permissions, rollback, time-zone rules, unavailable connections and concurrent claims. Browser fixtures exercise ambiguous creates across reload, undo, DST, cancellation and foreground recovery. The actual production smoke targets the isolated API and database.

On Windows, a custom-format backup from taskflow_test was restored into an independent temporary loopback PostgreSQL 19 cluster. The restored database contained 500 tasks and 50 pending reminders, with display zone Asia/Riyadh and migration 0003_taskflow_time_integrity. The temporary cluster and synthetic tasks were removed.

A real FastAPI restart preserved the synthetic task and the original create response under its original idempotency key. Request IDs differed between the two requests. With the test database port unavailable, the server still returned 200 for liveness and a sanitized 503 with a request ID for statistics.

## Evidence-closure decision

**CHANGES REQUIRED.** Automated evidence supports the tested Windows and Ubuntu configurations. Phase 4 still requires the reference performance and manual platform gates below. No release-support limitation was approved.

| Criterion | Classification | Evidence or remaining risk |
| --- | --- | --- |
| Production security, API error handling, PostgreSQL invariants, reminder and idempotency regressions | Verified with reproducible evidence | Run Pytest against migrated taskflow_test, the frontend unit suite, and the production Playwright matrix. The production smoke checks CSP, gzip and proxy rejection. The database tests exercise the completed-task relative reminder regression, expired undo, reminder claims and replay. |
| PostgreSQL backup and restore | Verified with reproducible evidence | Seed the synthetic fixture and dump taskflow_test using its migration login and custom format. Restore with pg_restore in one transaction into an independent PostgreSQL 19 cluster bound to 127.0.0.1 on a different port. Query task count, pending reminder count, time zone and Alembic revision. Stop and remove the temporary cluster and clean the source fixture. |
| Rendered automated accessibility and desktop or engine interoperability | Verified with reproducible evidence | The preset matrix covers sampled contrast, direction, keyboard and dialog focus, names, reduced motion and responsive widths. Windows desktop and Ubuntu engine evidence apply to their tested setups. |
| Actual visible-feedback traces, dedicated cold-backend sample and genuine hidden-tab resource sample | Automatically testable but not yet verified | Eligible-frame and simulated-visibility samples can miss delayed feedback, actual tab scheduling or cold server overhead. See the reference-run handoff. |
| Approved four-logical-processor Windows performance environment | Environment unavailable | The available eight-logical-processor host cannot certify the startup, interaction, transfer or resource budgets on the approved reference profile. Preserve the preliminary results. |
| NVDA speech and broad WCAG manual journeys | Requires physical device or manual human verification | Automated focus and computed styles leave spoken output, context changes and obstructed focus in real journeys unverified. |
| Actual macOS Safari and Chrome, physical Android Chrome and iOS Safari, notifications, battery and WAN-disabled operation | Requires physical device or manual human verification | Required devices are unavailable here. Engine and emulation tests leave device-specific layout, permissions, scheduling, sound and locality unverified. |
| Limiting the support matrix if an unverified platform is excluded | Explicit approval required for limited platform support | Record the excluded platforms and policy explicitly. The existing release matrix still applies. |

During closure an existing Edge test reproduced an intermittent delete-confirmation focus failure. The previous focus restoration competed with a scheduled focus request. The dialog now chooses the final focus target on close. Keyboard cancellation restores focus to the initiating button, and confirmed deletion moves it to the main landmark. The browser regression checks both outcomes.

Closure re-ran all 98 backend tests, pip check and alembic check on Windows. The frontend build, type check and four unit tests passed. Edge and Chrome each passed all ten browser tests. The new restore run again verified 500 tasks, 50 pending reminders, Asia/Riyadh and revision 0003_taskflow_time_integrity. A fresh restart and unavailable-database smoke again verified idempotent replay and sanitized 503 handling. All database writes used taskflow_test. The runtime role reported zero tasks, create records and reminder claim receipts after cleanup.

Ubuntu closure CI on b5305af passed all 98 backend tests without skips, four frontend unit tests, type check, production build, both dependency audits and ten browser tests per engine. [Full-stack run](https://github.com/AHMEDABDULLAH407/AI-Engineering-Journey/actions/runs/48548351751)
