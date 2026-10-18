import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import pkg from './package.json'

// The browser talks only to this server; /api, /readyz and /healthz are proxied to coordinator-service, so no CORS
// setup is needed in development. ATLAS_API_URL points the proxy elsewhere (default: a local coordinator).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const api = env.ATLAS_API_URL || 'http://localhost:9000'
  const proxy = { '/api': api, '/readyz': api, '/healthz': api }
  return {
    plugins: [react()],
    build: { chunkSizeWarningLimit: 900 }, // recharts is most of the bundle
    define: { __APP_VERSION__: JSON.stringify(pkg.version) },
    server: { host: '0.0.0.0', port: 3000, strictPort: true, proxy },
    preview: { host: '0.0.0.0', port: 3000, proxy },
  }
})
