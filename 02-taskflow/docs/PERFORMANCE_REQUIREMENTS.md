# TaskFlow v2.0.0 Performance Requirements

The following are initial targets. This planning update reports no measured results.

| Metric | Initial target | Measurement |
| --- | --- | --- |
| Cold opening | p75 at or below 2,000 ms | Navigation start to the first painted, interactive dashboard containing the first task page and statistics. Includes real startup splash and essential font transfer. A blank shell or error does not count as readiness. |
| Visible interaction feedback | p75 at or below 100 ms for each tested action | From pointer or keyboard input to visible feedback for opening the editor, save, complete, delete, undo, and filter switching. Measure through browser traces or Event Timing. Report final API-backed completion separately. |
| Initial compressed frontend transfer | Strictly below 500,000 bytes | Sum HTTP-encoded body sizes for the shell and all frontend resources fetched before readiness, including HTML, CSS, JS, fonts, logo, icon and splash assets. Report API bytes separately and include their latency in startup timing. Verify the production compression setup. |
| CPU, memory and battery | No continuous decorative animation, hidden-tab reminder polling, or sustained heap growth in repeated flows | Sample browser CPU, retained heap and request counts over five visible and five hidden minutes. Repeat three task/calendar navigation loops. Record power mode and a physical mobile battery observation. Establish numeric resource baselines before setting thresholds. |

## Measurement protocol

- Use a production build and local PostgreSQL. Proposed reference: Windows 11 x64 on a four-logical-core, 8 GB machine on AC power, with stable Chromium, 4× CPU slowdown, 10 Mbps download, 2 Mbps upload and 40 ms added latency applied to the loopback origin. Record exact OS, hardware, browser, build and throttling configuration. Include a separate unthrottled run and physical Android/iOS smoke checks. Fix the display zone to Asia/Riyadh for repeatability and record the font used. Release Cairo only if the complete build with Cairo passes the budgets. Repeat with the Arabic-capable system fallback if it does not. Mobile smoke does not substitute for the reference measurement.
- Seed 500 deterministic tasks with mixed-script Arabic labels, date-only, timed, undated, and completed cases, plus 50 pending reminders. Default list page size is 25. Run at least 20 cold navigations and 20 samples per tested interaction per resolved theme. Keep the backend warm for these runs, clear the browser resource cache for cold navigation, reset destructive fixtures, and record a separate cold-backend observation.
- Mark readiness after first page and statistics render and required controls are interactive. Confirm the splash has no artificial wait and no delayed transition gate. Capture traces, encoded body sizes, median and p75 by scenario, and settled interaction times. Test slow and failed API responses separately and ensure the UI retains focus without page reloads.
- Document resource observations and measurement limitations. Verify the 15-second foreground reminder poll, and verify it suspends in hidden tabs and resumes with the documented visibility and backoff rules.

Use the existing stack. Defer calendar or settings code where measurement shows a gain. Limit calendar query windows and reuse list data when correct. Use native date formatting, compact local fonts, CSS gradients, and restrained transitions. Consider new dependencies only after a measured requirement and comparison of alternatives. No external font or telemetry request belongs in the initial path.

The release report must include the reproducible setup, fixture seed, run data, pass/fail per target, browser versions and limitations. Review the reference profile with the user before treating it as the release gate. See [Roadmap](ROADMAP.md) and [UI and UX Design](UI_UX_DESIGN.md).
