# TaskFlow Phase 4 Security Review

## Findings

| Severity | Finding | Status |
| --- | --- | --- |
| Medium | The Phase 3 operating instructions used Vite preview for the built UI. The server lacked an explicit application CSP and artifact-only serving. | Fixed with an independent Node standard-library loopback server. |

No Critical or High security issue was confirmed in the reviewed local scope.

## Boundaries and evidence

- Both the production UI and the API keep their approved numeric loopback addresses. The shared proxy checks the actual Host, fixes upstream Host, preserves missing and duplicate Origins, strips forwarded headers, and logs a fixed diagnostic for upstream failures. FastAPI rejects unapproved write Origins. The app grants no CORS access.
- The production artifact allowlist serves build resources only. Tests verified CSP, nosniff, frame denial, gzip, unavailable repository files, missing and duplicate Host, missing and foreign Origin, preflight without an access grant, and server-issued request IDs.
- The CSP permits local JavaScript, styles, images, fonts, and fetch. It denies ambient resource fetches, embedded frames, plugins, and external form targets. Referrer policy omits the page URL. API responses use no-store through the web server.
- React text rendering and bidi isolation protect task titles. Bound SQL parameters and wildcard escaping preserve literal title search. PostgreSQL independently enforces scheduling constraints. The isolated CI database grants the runtime role data access within its scope and verifies that it cannot access the denied database.
- Appearance and sound are the only persistent browser preferences. An unresolved create operation is scoped to the tab and retained for safe replay. OS notification copy carries no task title.
- Ubuntu CI passed the strict PyPI audit of the Python lockfile and npm audit. The local pip-audit tool could not load the native tomli wheel under Windows Application Control. The policy was left in place.

The local release trusts accounts and processes on the same machine. Review supported platforms and deployment controls before any topology change. [Full-stack CI evidence](https://github.com/AHMEDABDULLAH407/AI-Engineering-Journey/actions/runs/48541381800)
