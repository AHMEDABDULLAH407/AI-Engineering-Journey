# TaskFlow v2.0.0 Requirements

## Scope

TaskFlow runs for one user on a trusted personal machine. The application has no authentication and trusts local OS accounts and processes. Shared or remote use, accounts, synchronization, notifications, and automatic v1 JSON import are outside scope. Task data persists in local PostgreSQL across reloads and restarts. A fresh installation starts empty.

## Functional requirements and acceptance criteria

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| R1 | Create and view tasks | A user can create a task with a Unicode title, optional due date, and optional priority. The server trims the title and accepts 1–200 characters after trimming. A new task is pending with medium priority by default. It appears in the default list and can be opened by UUID. Equal titles are allowed. Refreshing the page or restarting the application preserves the task. |
| R2 | Edit tasks | A user can change the title, priority, or due date and clear the due date. Unspecified fields remain as stored. Invalid input produces a field error and leaves the saved task intact. |
| R3 | Complete tasks | A user can mark a pending task complete from the task view or list. The completed state appears after refresh. Repeating completion preserves the first completion timestamp. A completed task remains editable. Reopening is outside the initial scope. |
| R4 | Delete tasks | The interface asks for confirmation. Cancelling preserves the task. Confirming removes it from the list, detail view, and statistics. A subsequent API lookup returns 404. |
| R5 | Priorities and due dates | The UI offers low, medium, and high priority. The due date is a calendar date and may be in the past. A pending task due before today in the configured application time zone is overdue. A pending task due today and any completed task are excluded from the overdue count. |
| R6 | Search and filter | The user can search titles by literal case-insensitive substring and combine the search with status, priority, and inclusive due-date bounds. Filters combine with AND. Dates exclude undated tasks when a bound is active. The list paginates, resets to its first page when filters change, and displays a distinct empty-result state with a way to clear filters. |
| R7 | Statistics dashboard | The dashboard shows total, pending, completed, and overdue counts across all tasks and refreshes after successful mutations. An empty database shows zeros. Total equals pending plus completed. Active list filters leave the dashboard counts global. |
| R8 | Responsive and accessible design | At 320 CSS pixels and desktop widths, all actions are reachable without horizontal page scrolling. Target [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/) in both themes, with contrast of at least 4.5:1 for normal text, 3:1 for large text, and 3:1 for required visual cues for controls and states against adjacent colors. All actions work by keyboard with visible, unobscured focus. Task state and errors have text or equivalent cues in addition to color. |
| R9 | Light and dark themes | First visit follows the system theme. A user can choose light or dark mode, and the choice persists in local storage across reloads. Text, controls, and focus indicators remain readable in both themes. |
| R10 | Failure handling | Views distinguish loading, empty, and error states. Failed saves retain entered values and map API field errors to controls. The UI suppresses duplicate in-flight submissions, retries an unresolved create with its original key and payload within the retry window, and refetches after ambiguous failures. |

## API and integrity acceptance criteria

| ID | Acceptance criteria |
| --- | --- |
| R11 | Errors share the documented envelope with stable field paths and codes. Absent create priority defaults to medium. Null title or priority, wrong types, invalid dates, NUL in title or q, unknown fields, and invalid empty requests produce the documented errors without changing task data. Null due_date means undated on create and clears it on edit. A list request without query parameters returns the default page. |
| R12 | A create uses one key per operation. An identical retry while the key is live in the 24-hour server window returns the original 201 body and Location, even after deletion. Two matching concurrent requests create one task. A different valid payload under a live key returns 409. An expired key is eligible for a new create. The UI stops retrying the original operation at its client deadline and directs the user to verify the outcome. |
| R13 | Reads and writes work through the local proxy and direct API access under the documented host and origin rules. Unapproved hosts and missing or foreign write origins are rejected without task changes. Cross-origin requests receive no CORS permission. |
| R14 | Concurrent completion preserves the first completion timestamp. Separate-field edits both persist and the last committed edit wins on the same field. A mutation after a committed deletion returns 404. List items and total share one snapshot. All dashboard counts share one snapshot and calendar date. |

See [Architecture](ARCHITECTURE.md) for the contracts and [Roadmap](ROADMAP.md) for release verification.
