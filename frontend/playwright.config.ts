import { defineConfig } from '@playwright/test'

/**
 * Браузерные тесты с локальными ответами API.
 *
 * Используем установленный системный Chrome (`channel: 'chrome'`), поэтому
 * браузеры Playwright скачивать не нужно.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:15173',
    serviceWorkers: 'block',
    screenshot: 'only-on-failure',
    channel: 'chrome',
    viewport: { width: 1280, height: 900 },
    locale: 'ru-RU',
  },
  globalSetup: './e2e/server.ts',
})
