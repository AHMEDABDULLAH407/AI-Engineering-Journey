import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: 'tests/browser',
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    browserName: 'chromium',
    launchOptions: process.env.TASKFLOW_BROWSER_EXECUTABLE ? { executablePath: process.env.TASKFLOW_BROWSER_EXECUTABLE } : {},
  },
  webServer: {
    command: 'npm run preview',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: false,
    timeout: 20000,
  },
});
