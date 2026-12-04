import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config'
import { BASE } from './tests/integration/coordinator'

// Frontend ↔ backend integration: the frontend's own src/api modules call a real coordinator, started by
// tests/integration/coordinator.ts. Run with `npm run test:integration` (needs uv); `npm test` never runs these.
export default defineConfig(env =>
  mergeConfig(viteConfig(env), {
    test: {
      environment: 'node',
      include: ['tests/integration/**/*.test.ts'],
      globalSetup: ['./tests/integration/coordinator.ts'],
      env: { VITE_API_BASE: BASE },
      testTimeout: 60_000,
      hookTimeout: 150_000,
      fileParallelism: false,
      reporters: ['default', 'junit'],
      outputFile: { junit: 'frontend-integration-tests.xml' },
    },
  }),
)
