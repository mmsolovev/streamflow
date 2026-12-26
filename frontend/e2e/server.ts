import type { FullConfig } from '@playwright/test'
import { createServer } from 'vite'

// Управляем Vite в процессе Playwright, чтобы закрывать сервер и на Windows.
export default async function startServer(config: FullConfig) {
  const { hostname, port } = new URL(config.projects[0].use.baseURL!)
  const server = await createServer({
    mode: 'e2e',
    cacheDir: 'node_modules/.vite-e2e',
    envDir: false,
    define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') },
    server: { host: hostname, port: Number(port), strictPort: true, hmr: false },
  })
  await server.listen()
  return () => server.close()
}
