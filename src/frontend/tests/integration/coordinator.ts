// Vitest global setup for the integration tests: start a real coordinator (in-memory store, built-in agents and
// harness stubs, fast polling) and stop it afterwards. Needs uv (https://docs.astral.sh/uv/). With
// ATLAS_TEST_COORDINATOR_URL set, the tests use that coordinator instead and nothing is started.
import { spawn, type ChildProcess } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export const PORT = 9123;
export const BASE = process.env.ATLAS_TEST_COORDINATOR_URL || `http://127.0.0.1:${PORT}`;

const SERVICE_DIR = fileURLToPath(new URL('../../../coordinator-service', import.meta.url));
let child: ChildProcess | undefined;
let log = '';

async function ready(timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (child?.exitCode != null) throw new Error(`coordinator exited (${child.exitCode}):\n${log}`);
    try {
      if ((await fetch(`${BASE}/readyz`)).ok) return;
    } catch {
      /* not listening yet */
    }
    await new Promise(r => setTimeout(r, 250));
  }
  throw new Error(`coordinator not ready at ${BASE} after ${timeoutMs / 1000} s:\n${log}`);
}

export async function setup() {
  if (process.env.ATLAS_TEST_COORDINATOR_URL) return ready(10_000);
  child = spawn('uv', ['run', '--quiet', 'python', '-m', 'atlas_coordinator'], {
    cwd: SERVICE_DIR,
    env: {
      ...process.env,
      ATLAS_PORT: String(PORT),
      ATLAS_STORE: 'memory',
      ATLAS_AUTH_MODE: 'dev',
      ATLAS_STUB_SERVICES: 'agents,harness',
      ATLAS_STRICT_CONTRACTS: 'true', // replies that drift from the contracts fail instead of passing
      ATLAS_POLL_INTERVAL_SECONDS: '0.1',
      ATLAS_READINESS_POLL_SECONDS: '0.1',
      ATLAS_RUN_POLL_SECONDS: '0.1',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  child.stdout?.on('data', d => (log += d));
  child.stderr?.on('data', d => (log += d));
  await ready(120_000); // the first `uv run` may install the service's dependencies
}

export async function teardown() {
  child?.kill('SIGTERM');
}
