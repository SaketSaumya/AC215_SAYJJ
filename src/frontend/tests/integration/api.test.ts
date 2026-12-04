// Frontend ↔ backend integration: the frontend's src/api modules against a real coordinator (agents and harness
// stubbed). Checks what the screens rely on: the fields they read, the error envelope, permissions, the event
// cursor, and that the responses recorded in tests/fixtures (used by the screen tests) still match the live API.
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { ApiError, http, setApiIdentity } from '../../src/api/client';
import { campaignsApi, platformApi } from '../../src/api/campaigns';
import { clarificationApi } from '../../src/api/clarification';
import { experimentsApi } from '../../src/api/experiments';
import { analysisApi } from '../../src/api/analysis';
import { provisioningApi } from '../../src/api/provisioning';
import type { CampaignDetail, Target } from '../../src/api/types';
import finished from '../fixtures/finished-campaign.json';
import awaiting from '../fixtures/awaiting-approval.json';

const QUICKPIZZA: Target = { type: 'docker_image', image: 'ghcr.io/grafana/quickpizza-local:latest', port: 3333, health_path: '/' };
const INTENT = 'Find the highest request rate GET / handles with p95 under 300 ms and under 1% errors.';
const DRAFT = { target: QUICKPIZZA, specs: [{ workload: { method: 'GET', path: '/' } }] };

/** A fresh development user per test file, so campaigns from other runs never mix in. */
const asUser = (id: string, role?: string) => setApiIdentity({ userId: `${id}-${Date.now()}`, role });

async function until(id: string, done: (d: CampaignDetail) => boolean, timeoutMs = 45_000): Promise<CampaignDetail> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const detail = await campaignsApi.get(id);
    if (done(detail)) return detail;
    if (Date.now() > deadline) throw new Error(`campaign ${id} stuck in ${detail.status}/${detail.phase}`);
    await new Promise(r => setTimeout(r, 200));
  }
}

const failure = (request: Promise<unknown>) =>
  request.then(() => { throw new Error('expected the request to fail'); }, (e: ApiError) => e);

// Fields whose keys are data (field names, headers, event payloads), not part of the response's shape.
const MAPS = new Set(['field_sources', 'env', 'headers', 'body', 'data', 'details', 'labels']);

/** Every field path of a response, nested objects and list items included ("items[].target.image"). */
function fieldPaths(value: unknown, prefix = ''): string[] {
  if (Array.isArray(value)) return value.flatMap(item => fieldPaths(item, `${prefix}[]`));
  if (!value || typeof value !== 'object') return [];
  return Object.entries(value).flatMap(([key, child]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    return [path, ...(MAPS.has(key) ? [] : fieldPaths(child, path))];
  });
}

/**
 * Fetch every endpoint of a recorded fixture from the live coordinator (CID → `id`) and check that each field the
 * recording has, at any depth, still exists: a renamed or removed field fails here, before the screen tests could
 * pass against an outdated recording.
 */
async function expectFixtureFields(fixture: Record<string, unknown>, id: string) {
  for (const [path, recorded] of Object.entries(fixture)) {
    const live = new Set(fieldPaths(await http.get(path.replace('CID', id))));
    const missing = [...new Set(fieldPaths(recorded))].filter(p => !live.has(p));
    expect(missing, `fields of ${path} missing from the live API`).toEqual([]);
  }
}

describe('platform', () => {
  it('is ready, in development sign-in, with agents and harness stubbed', async () => {
    const ready = await platformApi.ready();
    expect(ready).toMatchObject({ status: 'ready', workflow: true, auth_mode: 'dev' });
    expect(ready.stubbed_services.sort()).toEqual(['agents', 'harness']);
    expect(await platformApi.authConfig()).toEqual({ mode: 'dev', google_client_id: null });
  });

  it('lists the pre-approved QuickPizza target that New Test offers', async () => {
    asUser('targets');
    const { items } = await provisioningApi.targets();
    expect(items.find(t => t.id === 'quickpizza')?.target.image).toBe(QUICKPIZZA.image);
  });

  it('signs in a development user and keeps the id the frontend sends', async () => {
    setApiIdentity({ userId: 'ada@example.com' });
    const user = await platformApi.devLogin('ada@example.com');
    expect(user.id).toBe('ada@example.com');
    expect((await platformApi.me()).id).toBe('ada@example.com');
  });

  // Finding (see docs/ms4/frontend-test-report.md): the frontend sends the typed email as X-Dev-User, and the
  // coordinator treats X-Dev-User as an id and derives the email as "<id>@atlas.local" (api/deps.py current_user),
  // ignoring the email in the dev-login body. The UI then shows "ada@example.com@atlas.local". `it.fails` passes
  // while the issue exists and starts failing once it is fixed, as a reminder to turn it into a normal test.
  it.fails('known issue: development sign-in returns the email the user typed', async () => {
    setApiIdentity({ userId: 'ada@example.com' });
    const user = await platformApi.devLogin('ada@example.com');
    expect(user.email).toBe('ada@example.com');
  });
});

describe('a capacity campaign, as New Test, Live Run and Results drive it', () => {
  let detail: CampaignDetail;

  beforeAll(async () => {
    asUser('campaign');
    const created = await campaignsApi.create({ intent: INTENT, spec: DRAFT });
    expect(created).toMatchObject({ status: 'ACTIVE', phase: 'UNDERSTANDING' });
    detail = await until(created.id, d => d.phase === 'AWAITING_APPROVAL' || d.status !== 'ACTIVE');
  }, 60_000);

  it('understands and validates the request, ready for approval', async () => {
    expect(detail.phase).toBe('AWAITING_APPROVAL');
    expect(detail.validation?.status).toBe('ACCEPTED');
    expect(detail.spec_version).toBeGreaterThan(0);
    expect(detail.specs[0].target.image).toBe(QUICKPIZZA.image);
    const messages = await clarificationApi.messages(detail.id);
    expect(messages.find(m => m.role === 'user')?.content).toContain('p95 under 300 ms');
  });

  it('still has every field of the recorded campaign awaiting approval (the New Test screen tests)', async () => {
    await expectFixtureFields(awaiting, detail.id);
  });

  it('refuses an approval of an outdated spec version', async () => {
    const error = await failure(campaignsApi.approve(detail.id, detail.spec_version! + 1));
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(409);
  });

  it('runs to a capacity estimate and a final report once approved', async () => {
    const approved = await campaignsApi.approve(detail.id, detail.spec_version!);
    expect(approved.related_campaign_ids).toEqual([]); // New Test then opens Live Run, not a request group
    const done = await until(detail.id, d => d.status !== 'ACTIVE');
    expect(done).toMatchObject({ status: 'FINISHED', stop_reason: 'OBJECTIVE_REACHED' });
    expect(done.headline).toMatch(/rps/); // Home parses the capacity from the headline
    expect(done.estimate.capacity.point_rps).toBeGreaterThan(0);

    const report = await campaignsApi.report(detail.id);
    expect(report.estimate.capacity.lower_rps).toBeLessThanOrEqual(report.estimate.capacity.upper_rps!);
    expect(report.experiments.length).toBe(done.experiments);

    const list = await campaignsApi.list();
    expect(list.items.map(c => c.id)).toContain(detail.id);
  });

  it('serves every Results tab through the API modules the screen uses', async () => {
    const id = detail.id;
    const [experiments, history, feedback, stops, policy, evidence, deployments] = await Promise.all([
      experimentsApi.list(id), experimentsApi.history(id), analysisApi.feedback(id), analysisApi.stopDecisions(id),
      analysisApi.policyDecisions(id), analysisApi.evidence(id), provisioningApi.deployments(id),
    ]);
    expect(experiments.length).toBeGreaterThan(0);
    expect(experiments.every(x => x.status === 'FINISHED' && x.evidence?.experiment_id === x.id)).toBe(true);
    expect(history.length).toBe(experiments.length);
    expect(feedback.length).toBe(experiments.length);
    expect(stops.at(-1)?.decision).toBe('STOP');
    expect(policy.every(p => p.status === 'APPROVED')).toBe(true);
    expect(evidence.length).toBe(experiments.length);
    expect(deployments.every(d => d.cleaned)).toBe(true); // every round's sandbox was removed
  });

  it('still has every field of the recorded finished campaign (the Home, History and Results screen tests)', async () => {
    await expectFixtureFields(finished, detail.id);
  });

  it('pages the event log with ?after=, as Live Run polls it', async () => {
    // Sequence numbers are global across campaigns (other campaigns may write in between): check order, not values.
    const first = await campaignsApi.events(detail.id, 0, 5);
    const seqs = first.items.map(e => e.seq);
    expect(seqs).toHaveLength(5);
    expect(seqs.every((s, i) => i === 0 || s > seqs[i - 1])).toBe(true);
    expect(first.last_seq).toBe(seqs[4]);
    const rest = await campaignsApi.events(detail.id, first.last_seq);
    expect(rest.items.length).toBeGreaterThan(0);
    expect(rest.items[0].seq).toBeGreaterThan(first.last_seq);
    expect(rest.items.every(e => e.campaign_id === detail.id)).toBe(true);
    const none = await campaignsApi.events(detail.id, rest.last_seq);
    expect(none.items).toEqual([]);
  });
});

describe('errors the screens show', () => {
  it('answers NOT_FOUND for an unknown campaign', async () => {
    asUser('errors');
    const error = await failure(campaignsApi.get('does-not-exist'));
    expect(error).toMatchObject({ status: 404, code: 'NOT_FOUND' });
    expect(error.offline).toBe(false);
  });

  it('answers VALIDATION_ERROR, with the field, when New Test sends an invalid target', async () => {
    asUser('errors');
    const target: Target = { type: 'endpoint', url: 'https://sample.example.test', health_path: 'https://sample.example.test/health' };
    const error = await failure(campaignsApi.preview('Find the capacity.', target));
    expect(error).toMatchObject({ status: 422, code: 'VALIDATION_ERROR' });
    expect(error.details).toEqual(expect.arrayContaining([expect.objectContaining({ loc: ['body', 'target', 'health_path'] })]));
  });

  it('fills the targets from a description (New Test → Fill from description)', async () => {
    asUser('preview');
    const preview = await campaignsApi.preview(INTENT, QUICKPIZZA);
    expect(preview.status).toBe('RESOLVED');
    expect(preview.specs[0].slo.p95_latency_ms).toBe(300); // read from the description
  });

  it("keeps one user's campaign from another, but not from an admin", async () => {
    asUser('owner');
    const { id } = await campaignsApi.create({ intent: INTENT, spec: DRAFT });
    asUser('someone-else');
    expect(await failure(campaignsApi.get(id))).toMatchObject({ status: 403, code: 'FORBIDDEN' });
    asUser('operator', 'admin');
    expect((await campaignsApi.get(id)).id).toBe(id);
  });

  it('reports a refused connection as an offline coordinator', async () => {
    // A fresh copy of the client whose base URL is a closed port, so the request really is refused.
    vi.stubEnv('VITE_API_BASE', 'http://127.0.0.1:1');
    vi.resetModules();
    const offline = await import('../../src/api/campaigns');
    const error = await failure(offline.platformApi.ready());
    expect(error).toMatchObject({ status: 0, code: 'NETWORK', message: 'The coordinator is not reachable.' });
    expect(error.offline).toBe(true);
    vi.unstubAllEnvs();
    vi.resetModules();
  });
});
