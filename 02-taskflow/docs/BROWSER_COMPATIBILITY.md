# TaskFlow Phase 4 Browser Compatibility

| Host | Browser or engine | Evidence |
| --- | --- | --- |
| Windows 11 26H2 x64, build 26300.9974 | Microsoft Edge 158.0.4370.61 | Ten production browser tests passed in closure. |
| Windows 11 26H2 x64, build 26300.9974 | Google Chrome 158.0.8127.108 | Ten production browser tests passed in closure. |
| Ubuntu CI | Playwright Chromium 159.0.8154.6 | Ten production browser tests passed in closure. |
| Ubuntu CI | Playwright Firefox 159.0 | Ten production browser tests passed in closure. |
| Ubuntu CI | Playwright WebKit 27.2 | Ten production browser tests passed in closure. |

All browser rows included the production smoke against the actual loopback proxy, FastAPI, and PostgreSQL test target. Functional UI cases use controlled API fixtures. Viewport and touch emulation are separate from testing device hardware. WebKit is an engine result. The physical Android and iOS matrix, Safari on macOS and iOS, and physical touchscreen checks remain open. [Ubuntu closure run](https://github.com/AHMEDABDULLAH407/AI-Engineering-Journey/actions/runs/48548351751)

## Physical and manual verification checklist

Keep all three services on the same device and bind to loopback. For mobile UI-only evaluation, an already authorized isolated QA origin with synthetic data can provide partial UI evidence. Same-device release evidence requires the actual approved topology. If the device cannot run the stack locally, record the limitation for explicit release-support approval.

- Record device model, OS and browser version, input mode, build SHA, serving topology and the verified address. Use actual Safari on macOS and iOS for Safari evidence. Also run Chrome on macOS.
- On Android Chrome and iOS Safari, test portrait, landscape, touch targets, zoom and text scaling, Arabic wrapping, date controls, editor keyboard and scroll behavior. Create, filter, edit, delete and undo a synthetic task. Try a timed task and verify its display zone.
- Check denied and granted notification permissions, sound activation, foreground delivery, snooze and resumption from an actual background tab. Record system notification wording and the physical battery observation. Verify behavior after reopening without expecting delivery while closed.
- On a dedicated QA device disable external network access while preserving loopback. Confirm a cold start and synthetic CRUD. Record the device setting and browser request evidence. Confirm a stopped local API produces recovery text and prevents writes.
- Run macOS Safari and Chrome with keyboard and touchpad, including dialogs, calendar and recovery. Ubuntu WebKit provides separate engine evidence.

Physical Apple and Android devices are unavailable in the current environment. Current evidence covers Windows desktop Edge/Chrome and Ubuntu CI engines. Touch and compact viewport evidence uses emulation. Release support claims for the unverified platforms remain open.
