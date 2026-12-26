import { fileURLToPath } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  envDir: mode === 'sandbox' ? false : undefined,
  plugins: [
    react(),
    tailwindcss(),
    mode === 'sandbox' && {
      name: 'local-sandbox',
      apply: 'serve',
      configResolved() {
        if (!process.env.SANDBOX_KEY) throw new Error('Start Sandbox with dev.ps1')
      },
      transformIndexHtml: {
        order: 'pre',
        handler(html, context) {
          const path = context.originalUrl?.split('?')[0]
          const entry = '<script type="module" src="/sandbox/index.ts"></script>'
          if (path === '/dev' || path === '/dev/') {
            return html.replace('<script type="module" src="./src/main.tsx"></script>', entry)
          }
          return html.replace('</body>', entry + '</body>')
        },
      },
    },
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    ...(mode === 'sandbox' && {
      cors: false,
      headers: {
        'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self' ws://127.0.0.1:15174; frame-src 'none'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'",
      },
    }),
    // На Windows HMR-сканер иногда не замечает правки (особенно после
    // замены файла целиком) — страница остаётся на старой версии модуля.
    // Опрос файловой системы надёжнее нативных событий.
    watch: {
      usePolling: true,
    },
    proxy:
      mode === 'e2e'
        ? undefined
        : {
            '/api': {
              target: mode === 'sandbox' ? 'http://127.0.0.1:18091' : 'http://127.0.0.1:8001',
              changeOrigin: mode !== 'sandbox',
              headers: mode === 'sandbox' ? { 'x-sandbox-key': process.env.SANDBOX_KEY! } : {},
            },
          },
  },
  test: {
    // Юнит-тесты — только в `src/`, e2e-сценарии живут в `e2e/` (Playwright).
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
    environment: 'node',
  },
}))
