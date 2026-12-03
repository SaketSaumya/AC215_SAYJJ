import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config'

// Component and unit tests run in jsdom. The older logic tests in tests/*.test.mjs keep running under `node --test`,
// so this config only picks up .ts/.tsx test files.
export default defineConfig(env =>
  mergeConfig(viteConfig(env), {
    test: {
      environment: 'jsdom',
      setupFiles: ['./tests/setup.ts'],
      include: ['tests/unit/**/*.test.{ts,tsx}'],
      restoreMocks: true,
      coverage: {
        provider: 'v8',
        include: ['src/**/*.{ts,tsx}'],
        exclude: ['src/main.tsx', 'src/vite-env.d.ts', 'src/api/types.ts'],
        reporter: ['text', 'html', 'json-summary', 'cobertura'],
        reportsDirectory: 'coverage',
        // The MS4 gate, as for the backend (scripts/test_backend.sh): `npm run test:coverage` fails below 50%.
        thresholds: { lines: 50, statements: 50 },
      },
      reporters: ['default', 'junit'],
      outputFile: { junit: 'frontend-tests.xml' },
    },
  }),
)
