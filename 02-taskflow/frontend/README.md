# TaskFlow Arabic Web

TaskFlow Web runs on a trusted personal device. It uses React, TypeScript, Vite and Tailwind CSS with an exact npm lockfile. The Arabic shell declares RTL. Appearance and sound are stored in the browser profile. Only an unresolved create operation is stored in the current tab. Tasks, reminders and the shared display time zone are stored by the backend.

## Run locally

Use Node.js 24.19.0 with npm 11.17.0. Start the migrated backend on `http://127.0.0.1:8000` using its loopback launcher. Then run the following from this directory. On Windows, use `npm.cmd` if PowerShell blocks the npm script shim.

```sh
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Use that exact origin. The development and preview servers bind to loopback, enforce the expected Host and proxy `/api` to the backend while preserving Origin and stripping forwarded headers. Upstream failures produce a fixed diagnostic code without request data. Reload manually after source changes because the development WebSocket is disabled. The built-in preview is for local checking. A release host needs the same reviewed loopback and proxy policy.

## Run the production build locally

Start the backend first using its supported loopback launcher. Build the frontend, then run the production loopback server.

```sh
npm ci
npm run build
npm start
```

Open `http://127.0.0.1:5173`. The production process uses Node's standard library and serves only the built HTML, JavaScript, CSS, and optional local fonts. It enforces the same proxy rules, sends a same-origin content security policy, and serves gzip-encoded static resources when accepted.

## Verify

```sh
npm test
npm run typecheck
npm run build
npx playwright install chromium
npm run test:browser
```

The browser suite uses the built local app and controlled API fixtures. To use an installed Chromium-family browser, set `TASKFLOW_BROWSER_EXECUTABLE` to its executable. Select a Playwright engine with `TASKFLOW_BROWSER_ENGINE=chromium`, `firefox`, or `webkit`. For real API verification, start the backend with `TASKFLOW_API_TARGET=test` against the migrated `taskflow_test` database and its limited runtime role. Set `TASKFLOW_REAL_API=1` in the test shell and run `npm run test:browser`. Playwright starts and stops the production server.

## Browser behavior

The app uses Arabic-capable system fonts and local assets. The Cairo choice remains conditional on the performance protocol. The mobile layout is responsive at narrow CSS widths. Browser and device support require the separate platform release checks.

Reminders are best effort during foreground use. Delivery uses server claims, optional sound after user activation, and optional session-level OS notification permission. Browser shutdown and device suspension can prevent alerts. Missed reminders can be reviewed silently in the app. On API failure the UI can recover without reloading and preserves form drafts. A create retry reuses the saved key and payload during its 24-hour window.
