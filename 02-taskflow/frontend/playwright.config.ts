import { defineConfig } from '@playwright/test';
const browserName = process.env.TASKFLOW_BROWSER_ENGINE === 'firefox' ? 'firefox' :
  process.env.TASKFLOW_BROWSER_ENGINE === 'webkit' ? 'webkit' : 'chromium';
export default defineConfig({
  testDir: 'tests/browser',
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    browserName,
    launchOptions: process.env.TASKFLOW_BROWSER_EXECUTABLE ? { executablePath: process.env.TASKFLOW_BROWSER_EXECUTABLE } : {},
  },
  webServer: {
    command: 'npm start',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: false,
    timeout: 20000,
  },
});
