# TaskFlow Phase 4 Accessibility Report

The target remains WCAG 2.2 AA. The production browser suite exercised Arabic document language and direction, mixed Arabic and English titles inside bidi isolation, keyboard dialog activation and return, reduced motion, and layouts at 320, 768, and 1,280 CSS pixels. Tablet touch emulation covered settings. Tests checked the 4.5:1 text target for the primary action and zone field, and the 3:1 border target for the zone control, across the six accents and both resolved themes. System mode responded to an emulated color-scheme change.

The review found that the status filter's accessible name could include its options. It now exposes an explicit Arabic name. The delete flow assigns focus to the main region because the row that opened the confirmation no longer exists.

The browser checks exercise native semantic controls and accessible names. Full manual screen-reader testing and an exhaustive WCAG audit across controls, states and platforms remain pending before any conformance assessment.

## Evidence closure and manual NVDA checklist

The expanded production suite exercises all six accent presets in both resolved themes. Each pair checks Arabic language and direction, mixed-script title isolation, named navigation and status filter, the reduced-motion splash, and page width at 320, 768 and 1,280 CSS pixels. It checks an actual Tab from completion to edit, the rendered focus outline and its 3:1 contrast against the task panel, a 3:1 large-heading contrast check, Enter to open the named dialog, title focus, and Escape to return focus. The existing preset matrix covers normal text and field borders. This is targeted browser coverage. Remaining controls, visually obscured focus across full journeys, and spoken output require manual evidence.

### Manual Windows NVDA run

Use a clean Edge or Chrome profile with NVDA on Windows and synthetic tasks in the same-device test deployment. Record build SHA, Windows, browser and NVDA versions, Arabic voice and Speech Viewer output. Run at desktop and compact viewport sizes. Keep focus visible throughout and record any accent or theme where it disappears.

| Step | Expected result |
| --- | --- |
| Open TaskFlow and move with Tab, Shift+Tab, landmarks and headings. Activate the skip link. | Arabic title and logical reading order. Skip lands in main content. Names and roles distinguish navigation, filters and task actions. |
| Read an Arabic task title containing Latin text and numbers. | Words and punctuation remain meaningful. The task action names identify their purpose. |
| Open add/edit with Enter. Move forward and backward, then press Escape. Confirm a separate delete and try undo. | The dialog title is announced, focus stays inside, and focus returns predictably on cancel or deletion. Deletion and undo are announced. |
| Trigger a server validation error in the task editor and retry. | The error is announced, associated with its field, and the draft stays intact. |
| Navigate the calendar, change months, select a day and open a task. | The day, selection and task association are understandable in speech and by keyboard. |
| Trigger an active reminder, snooze it and inspect missed reminders. | The reminder is announced without disrupting current focus. Snooze is identifiable. Missed reminders stay silent until inspected. |

Record expected and actual output for each step. Attach a sanitized excerpt of Speech Viewer or a screen recording for failures. Spoken output and exhaustive WCAG review remain open.
