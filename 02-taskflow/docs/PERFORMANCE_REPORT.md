# TaskFlow Phase 4 Performance Report

## Scope and method

The four-logical-core Windows 11 reference profile was approved. The available Windows host reported build 26300, Intel Core i7-8565U, eight logical processors, and 8 GiB of RAM. Chrome 158.0.8127.108, the built loopback server, and PostgreSQL 19.0 on taskflow_test were used. Local results are preliminary because the host differs from the approved profile.

The fixture seeded 500 deterministic task IDs, mixed-script titles, the three deadline types, completed tasks, and 50 future reminder occurrences. The time zone was Asia/Riyadh. Each theme had 20 fresh browser contexts with HTTP cache disabled. The throttled pass used Chrome DevTools emulation at 4× CPU, 10 Mbps down, 2 Mbps up, and 40 ms of added latency. Each scenario was sampled 20 times per theme.

The startup timer used navigation start through the first task page, statistics, available add action, font readiness, and a paint boundary. Action feedback used the first eligible frame after actual input dispatch. The settled column waited for the expected UI state and includes browser automation synchronization overhead. API latency is the duration of the slower initial task and statistics request in each sample. Transfer is HTTP encoded body size, separate from build output size.

## System-font baseline

| Scenario | Light median / p75 | Dark median / p75 |
| --- | ---: | ---: |
| Cold startup unthrottled | 566 / 644 ms | 512 / 547 ms |
| Cold startup throttled | 2,136 / 2,277 ms | 2,095 / 2,309 ms |
| Initial API throttled | 65 / 68 ms | 69 / 71 ms |

The throttled baseline exceeded the 2,000 ms target. Initial frontend transfer was 83,838 bytes in both themes, below 500,000 bytes. API transfer for the sampled startup was up to 8,421 bytes. The baseline dashboard JavaScript was 255.00 kB raw and 79.43 kB gzip. Calendar code was a separate chunk.

| Throttled action | Light p75 feedback / settled | Dark p75 feedback / settled |
| --- | ---: | ---: |
| Open editor | 127 / 197 ms | 75 / 120 ms |
| Save | 118 / 580 ms | 67 / 396 ms |
| Complete | 99 / 559 ms | 51 / 388 ms |
| Delete | 94 / 515 ms | 51 / 396 ms |
| Undo | 112 / 509 ms | 53 / 354 ms |
| Switch filter | 138 / 393 ms | 74 / 263 ms |

Four Light-mode scenarios exceeded the 100 ms feedback target in this pass. In the unthrottled pass, all measured feedback p75 values were at or below 36 ms. Under throttling, three Calendar and Dashboard navigation loops recorded about 1.31 seconds of cumulative renderer task time in Light and 1.82 seconds in Dark. After explicit garbage collection, heap changed from 5.03 to 4.94 MB in Light and from 5.02 to 4.95 MB in Dark.

## Reproduce

Use the test connection and its limited role to seed an empty taskflow_test with `backend/tests/performance_fixture.py`. Run the built frontend via `npm start` and start FastAPI in a process configured with `TASKFLOW_API_TARGET=test`. From the frontend directory run `node tests/performance.ts .npm-cache/phase4-performance.json` and repeat with `--throttle`. Use `--startup-only` for a targeted cold-start comparison. The script produces raw samples and a separate file listing synthetic claim IDs. Pass the claim file to the fixture cleanup command with `--claims`. Keep the measurement artifacts outside the tracked files.

## Optimized startup and font comparison

Time-zone options now render only in the editor or settings. On the same throttled host, a second cold-start pass used 20 samples per theme and font choice.

| Font | Light median / p75 | Dark median / p75 | Peak initial frontend bytes | Peak observed layout shift |
| --- | ---: | ---: | ---: | ---: |
| Arabic system fonts | 1,454 / 1,575 ms | 1,510 / 1,601 ms | 83,872 | 0 |
| Local Cairo candidate | 1,403 / 1,533 ms | 1,356 / 1,396 ms | 149,107 | 0.0045 |

The Cairo experiment used the Arabic and Latin variable WOFF2 subsets from `@fontsource-variable/cairo@5.3.1`, verified against its SHA-512 registry integrity. The browser transferred 64,716 font bytes. A side-by-side Chrome rendering check showed readable connected Arabic, mixed-script titles, and numeric dates in both fonts without sample overflow. Both candidates met the preliminary cold-start and transfer targets. The sequential runs cannot attribute the timing difference to font choice alone. A cross-platform readability review and full verified reference profile remain pending. The system font stack stays in the production build.

The optimized system-font build also ran another 20 samples per action and theme under throttling. Its eligible-frame feedback p75 met the 100 ms preliminary budget in all sampled cases.

| Optimized action | Light p75 feedback / settled | Dark p75 feedback / settled |
| --- | ---: | ---: |
| Open editor | 82 / 138 ms | 75 / 124 ms |
| Save | 79 / 402 ms | 68 / 393 ms |
| Complete | 64 / 387 ms | 51 / 356 ms |
| Delete | 65 / 397 ms | 48 / 382 ms |
| Undo | 66 / 363 ms | 55 / 354 ms |
| Switch filter | 92 / 265 ms | 71 / 253 ms |

## Sustained browser activity

Two Chrome renderers ran five real-time minutes concurrently. The active renderer made 19 reminder poll requests after startup and added 178 ms of renderer task time. Its collected heap settled from 2.53 MB at the start to 2.76 MB and stayed level over the last three samples. Headless Chrome kept reporting the background test page as visible, so its hidden state was simulated. That renderer made zero reminder poll requests, added 88 ms of task time, and kept its heap around 2.54 MB. Browser routing blocked non-loopback requests and neither window attempted one. Physical battery measurements and verification with a genuinely backgrounded browser remain open.

`--resources-only` reproduces the resource sample. `--actions-only` repeats the interaction samples without repeating cold startup.

## Reference-run handoff

Closure host inspection reported Windows 11 26H2 x64, build 26300.9974, Intel Core i7-8565U, eight logical processors, and 8,471,760,896 bytes of OS-visible memory. Windows reported AC power offline during closure. The earlier measurements have no recorded AC status. Chrome 158.0.8127.108 and PostgreSQL 19.0 were available. The approved four-logical-processor reference environment was unavailable. DevTools throttling controls renderer execution while the host retains eight logical processors. The existing measurements remain preliminary and predate the closure focus fix.

Existing raw local artifacts are in `02-taskflow/frontend/.npm-cache/`. They are excluded from Git.

| Evidence | Raw file |
| --- | --- |
| Baseline full runs | `phase4-unthrottled.json`, `phase4-throttled.json` |
| Optimized system and Cairo startup | `phase4-optimized-system.json`, `phase4-optimized-cairo.json` |
| Optimized actions | `phase4-optimized-actions.json` |
| Sustained resource observations | `phase4-resources.json` |
| Visual font comparison | `phase4-font-proof.png` |

On the approved machine, record OS build, processor count, installed and visible RAM, AC status, Chromium version, Git SHA and the PostgreSQL version. Verify the API and built UI listen on loopback and use the empty migrated `taskflow_test` database. Run `npm ci`, `npm run build` and `npm start` in the frontend. Set `TASKFLOW_API_TARGET=test` for the supported FastAPI launcher and the measurement shell.

From the backend directory, run the following in the isolated test environment before each candidate pass.

```powershell
.\.venv\Scripts\python.exe -B -c "import runpy; runpy.run_path('tests/performance_fixture.py', run_name='__main__')" seed
```

From the frontend directory, set `TASKFLOW_BROWSER_EXECUTABLE` to stable Chromium and run each pass with a separate output path.

```powershell
New-Item -ItemType Directory -Force .npm-cache | Out-Null
node tests/performance.ts .npm-cache/reference-unthrottled.json
node tests/performance.ts .npm-cache/reference-throttled.json --throttle
node tests/performance.ts .npm-cache/reference-resource.json --resources-only
```

Between passes, run the fixture script with `cleanup --claims <absolute-path-to-the-run.json.claims.json>`, then reseed. The harness supplies 20 samples per action and per theme. Recheck the raw JSON for complete sample counts, encoded bytes and agreed throttles. Supplement the harness with Chromium Performance traces or Event Timing for actual visible feedback, a separate cold-backend run, slow and failed API cases, and five minutes on a genuinely hidden tab with poll counts. Record physical Android/iOS smoke and battery observations separately. For a Cairo candidate, use the verified Arabic and Latin WOFF2 subsets in a separate local build and repeat the same protocol. If Cairo misses any release budget, retain the measured system-font fallback.

The reference performance gate remains open. The eligible-frame timing proxy and simulated hidden state support preliminary comparisons. They leave visible-feedback timing and genuine background scheduling to be verified.
