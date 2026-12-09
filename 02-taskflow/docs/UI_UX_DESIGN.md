# TaskFlow v2.0.0 UI and UX Design

## Arabic-first interface

Set document language to Arabic and layout direction to RTL. Localize buttons, menus, calendar and date controls, notifications, labels, feedback, empty states, accessible names and errors. Use logical CSS properties and mirror controls where direction changes meaning. Keep mixed Arabic, Latin and numeric user content unchanged with bidi isolation. TaskFlow is the brand wordmark. OS and browser permission dialogs follow the platform language.

Use locally hosted, subsetted Cairo WOFF2 with only necessary weights if it passes the release performance budgets. If it fails, ship an Arabic-capable measured system fallback. Compare it with an Arabic-capable system fallback for readability, transfer size and layout stability before selecting the shipped font. Format dates with Intl in Arabic using the Gregorian calendar. Default to Asia/Riyadh and allow the user to choose another IANA display zone in Arabic Settings. Show converted timed instants with their display zone outside the calendar, the recorded wall time and zone in calendar rows, and offset choices for ambiguous scheduling times. Translate safe API codes and paths locally, with Arabic fallbacks for unknown or unreachable responses. A server-issued request ID can be displayed as a copyable support reference.

## Screens and interactions

| Screen | Behavior and acceptance |
| --- | --- |
| Splash | Center the TaskFlow logo above **نظّم وقتك، وحقق أهدافك.** on a multicolor gradient adapted to light and dark. A soft opacity fade is optional while startup runs and is skipped under reduced motion. A controlled readiness signal renders the dashboard immediately, even when the fade has not finished. Verify the absence of a progress bar, spinner, percentage, loading copy, and artificial delay. On startup failure show Arabic copy such as “تعذّر فتح التطبيق. حاول مرة أخرى.” and an “إعادة المحاولة” action. |
| Dashboard | Start directly after splash. Show global task counters, tasks, a prominent add action, and navigation to calendar and settings. Verify there is no login, account flow, email or password form, or mandatory onboarding. |
| Task editor | Separate no due date, date-only, and date/time choices. Show Arabic priorities, zone and overlap disambiguation, and optional reminder fields. Keep the draft and associate Arabic errors with fields. Add, edit and complete with touch and keyboard. Changes update the relevant view without a whole-page reload. |
| Delete and undo | Confirm deletion, announce it, and offer “تراجع” during the server-issued window. Restore the same task or explain expiry in Arabic. Return focus predictably if the deleted row had focus. |
| Calendar | Provide an Arabic month grid and a compact agenda. Group by recorded date and label time, zone and no-time cases clearly. Keyboard users can navigate dates and open or leave the calendar. Undated tasks remain in the task list. |
| Reminders | Offer explicitly timed reminders and valid relative offsets. Include optional sound, voluntary OS permission controls, an Arabic in-app fallback, and “تأجيل لمدة ١٠ دقائق”. Distinguish missed reminders without replaying them as a sound burst. |

## Themes and accessibility

Use light pastel surface and gradient tokens with separate readable text, border and action tokens. Offer six selectable presets: Purple (default, بنفسجي), indigo (نيلي), teal (فيروزي), green (أخضر), rose (وردي) and amber (كهرماني). Accent presets do not determine semantic warning and priority colors. Support Light, Dark and System. Apply saved mode and accent before first paint when possible. System responds to OS changes while selected. Switching appearance preserves focus and draft state.

Target WCAG 2.2 AA at 320 CSS px, tablet, and desktop widths for all six accents in both resolved themes. Verify 4.5:1 for ordinary text, 3:1 for large text, and 3:1 for the required non-text cues. Communicate task status through text as well as color. Check visible unobscured focus, logical RTL reading and tab order, dialog focus restoration, touch and keyboard activation, and accessible announcements. Prefer 44 CSS px touch targets. Use short opacity or transform transitions when useful and respect reduced motion for splash and subsequent navigation. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

Purple is approved as the default. Verify the conditional Cairo choice and review the Arabic copy during prototype testing. Keep fonts and brand assets within [the startup budget](PERFORMANCE_REQUIREMENTS.md). Acceptance IDs and release checks are in [Requirements](REQUIREMENTS.md) and [Roadmap](ROADMAP.md).
