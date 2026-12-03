import { defineConfig, devices } from '@playwright/test'

// Testler demo (mock) derlemesine karşı çalışır: backend gerekmez, API istekleri tarayıcıda MSW ile
// yanıtlanır. Base path GitHub Pages yayınıyla (frontend-pages.yml) aynıdır.
const BASE_PATH = '/Movie-Reviews-System/'
const PORT = 4174
const isCI = Boolean(process.env.CI)

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [['github'], ['html', { open: 'never' }]] : [['list'], ['html', { open: 'never' }]],
  expect: { timeout: 10_000 },
  use: {
    baseURL: `http://localhost:${PORT}${BASE_PATH}`,
    trace: 'on-first-retry',
    contextOptions: { reducedMotion: 'reduce' },
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npm run build && npm run preview -- --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}${BASE_PATH}`,
    env: { VITE_USE_MOCK: 'true', VITE_BASE_PATH: BASE_PATH },
    reuseExistingServer: !isCI,
    timeout: 180_000,
  },
})
