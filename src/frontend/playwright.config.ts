import { defineConfig, devices } from '@playwright/test'

// System (end-to-end) tests in a real browser against the whole application started with Docker Compose
// (scripts/start_local.sh, the frontend on http://localhost:3000). E2E_BASE_URL points them elsewhere.
export default defineConfig({
  testDir: './e2e',
  timeout: 10 * 60_000, // a real capacity campaign runs k6 for several rounds
  expect: { timeout: 15_000 },
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }], ['junit', { outputFile: 'e2e-results.xml' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://localhost:3000',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
