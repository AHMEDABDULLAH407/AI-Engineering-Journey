# TaskFlow v2.0.0 Roadmap

| Phase | Work | Exit gate |
| --- | --- | --- |
| 0. Planning | Review v1 and capture scope, acceptance criteria, API, data model, security, and verification. | The three planning documents agree on behavior and boundaries. |
| 1. Backend foundation | Define Pydantic schemas and error mapping, configure local loopback and proxy rules, and create migrations for tasks and create request records. | A clean PostgreSQL database migrates successfully and service configuration and constraints are covered by tests. |
| 2. Task and statistics API | Implement the REST contract, idempotent creation, locking rules, filters, pagination, and aggregates. | Pytest against PostgreSQL verifies the OpenAPI contract, request validation, replay, transactions, and concurrent access. |
| 3. Web application | Implement responsive task flows, dashboard, theme preferences, accessible states, and retry with the original create key. | Acceptance checks pass at mobile and desktop widths in light and dark mode, including keyboard use and measured contrast. |
| 4. Hardening and CI | Verify failure handling, local origin controls, accessibility, and database backup/restore. Add a separate GitHub Actions workflow scoped to v2 and its workflow file. | Backend tests, type checking, production build, and local browser smoke checks pass. |
| 5. Release readiness | Validate a clean local installation and document launch, migration, backup, and restore. | Record verification of R1–R14 before proposing a release. |

## Verification plan

| Coverage | Method and expected result |
| --- | --- |
| R1–R5 data and mutations | Pytest unit tests cover trimming, Unicode, length, priority defaults, strict fields, and absent versus null inputs. FastAPI integration tests against PostgreSQL exercise all mutation and detail responses, duplicate titles, preserved UUIDs, persistence across sessions, and repeated completion. A failed write leaves the prior row intact. Concurrent edits to separate fields preserve both changes. |
| R6 query contract | Seed PostgreSQL with matching and nonmatching data. Verify combined filters, same-day inclusive bounds, undated rows, mixed case and Arabic titles, literal %, _ and escape characters, invalid range and pagination, stable order for equal creation times, and empty pages with correct totals. |
| R7 statistics | With a fixed clock test zero counts and pending, completed, and overdue totals. Test today versus yesterday, completed tasks with past due dates, and a configured time-zone boundary where the UTC date differs. |
| R8–R10 browser acceptance | At 320 CSS pixels and desktop widths in each theme, measure contrast for normal text (4.5:1), large text (3:1), and required control and state cues (3:1). Check visible and unobscured focus, logical keyboard order, keyboard activation, focus return on dialogs, and task status and errors without color. Verify theme defaults and persistence, dashboard refresh, and loading, empty, and failure states. |
| R11 validation and errors | With a valid Host, Origin, and create key, test absent priority (medium), null title/priority (422), and absent/null due_date on create and null clearing on PATCH. Test wrong JSON types for all three fields, invalid date format and impossible dates in body and query, a valid leap date, and NUL or invalid Unicode text in title and q before database access. Test unknown and read-only fields, duplicate keys or parameters, empty bodies and objects, non-object/malformed JSON, wrong media type, and nonempty bodies on bodyless writes. Verify default list parameters, strict bounds, and invalid UUIDs. Assert error schema, paths and codes, unchanged storage, and sanitized 500/503 responses. |
| R12 idempotency | Use PostgreSQL and independent request sessions. Test missing, malformed, and duplicate keys, normalized payload equivalence, two matching concurrent creates (one row and identical 201, body, Location), and concurrent different payloads (one 201, one 409). Verify rollback leaves neither record, replay after a lost response or edit preserves the original snapshot, replay after deletion stays 201 with detail GET 404, and replay at/after expiry is a new create. Exercise cleanup and replay around expiration. In the browser verify retry with the same key and payload after an ambiguous response and same-tab reload, plus cutoff, conflict, and expired-session guidance. |
| R13 local access | Verify loopback bindings for UI, API, and database. Test direct and proxied reads/writes with approved Host and allowed write Origin. Reject missing, duplicate, or unapproved Host and missing, duplicate, null, or foreign write Origin at the documented hop. Verify forwarded headers cannot override decisions and cross-origin GET/OPTIONS responses grant no CORS permission. Confirm rejected writes leave storage unchanged. Exercise body-size limits, safe title rendering, redaction, runtime privileges, and local backup/restore. |
| R14 concurrency | Use separate PostgreSQL connections and controlled scheduling without timing sleeps. Hold row locks to force ordering for both completion requests, same-field and separate-field PATCH, and both orders of delete versus update. Assert stable completion timestamps, winning field values, 200/204/404 outcomes, final stored state, and rollback recovery. With a concurrent writer, verify page rows and total match one committed snapshot, including an empty page, and statistics match one committed snapshot with one configured-zone date. |

Use isolated PostgreSQL test data and deterministic time inputs. Exercise constraints and transactions on PostgreSQL to match local runtime behavior. The separate v2 GitHub Actions workflow should provision a PostgreSQL service on an Ubuntu runner, apply migrations, run Pytest, and type-check and build the frontend. Run a Windows local startup smoke check and keep equivalent local CI commands available without paid infrastructure.

## Risks and decisions to revisit

| Risk | Planned response |
| --- | --- |
| PostgreSQL configuration and permissions can delay first launch, particularly on Windows. | Verify setup on Windows and Ubuntu early. Document ports, configuration, role setup, and migration errors. |
| Calendar dates and server timestamps can produce inconsistent overdue counts. | Keep due dates date-only, publish the application zone, and test midnight and daylight-saving boundaries. |
| Multiple tabs or a lost response can leave stale state. | Use locked row updates and a 24-hour server replay window. Recheck current state after ambiguous outcomes. Clock changes, delayed arrivals, and lost tab state can limit safe retry. |
| Idempotency snapshots contain historical task data. | Scope them to the local database, expire them after 24 hours, and use bounded cleanup and protected backups. |
| v1 users may expect existing JSON tasks to appear automatically. | Document the fresh-start behavior and retain v1 as the way to access existing data until an import is designed. |
| A network binding or proxy change can widen the local trust boundary. | Test startup bindings and origin enforcement before release and revisit the architecture before enabling remote access. |

The next implementation milestone is Phase 1, starting with the backend skeleton, the initial PostgreSQL migration, and tests for validation and persistence.
