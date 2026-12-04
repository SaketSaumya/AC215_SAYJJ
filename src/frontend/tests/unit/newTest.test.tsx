// New Test: choose a source, describe the test, submit, then review and approve the plan the coordinator returns.
import { describe, expect, it } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AWAITING_ID, apiError, fixtures, mockBackend, renderApp, reply } from '../helpers';

const QUICKPIZZA = 'ghcr.io/grafana/quickpizza-local:latest';
const awaitingDetail = fixtures.awaiting['/api/v1/campaigns/CID'] as unknown as { specs: unknown[]; field_sources: Record<string, string>; spec_version: number };
const SLOW = { timeout: 3000 };

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const bodyOf = (call: unknown[] | undefined) => JSON.parse(String((call?.[1] as RequestInit).body));
const callTo = (calls: unknown[][], method: string, path: string) =>
  calls.find(([url, init]) => String(url).split('?')[0].endsWith(path) && ((init as RequestInit | undefined)?.method ?? 'GET') === method);

describe('New Test: source step', () => {
  it('needs a source before continuing', async () => {
    mockBackend();
    renderApp('#/new');
    const next = await screen.findByRole('button', { name: 'Continue →' });
    expect(next).toBeDisabled();
    await userEvent.type(screen.getByPlaceholderText('ghcr.io/grafana/quickpizza-local'), 'ghcr.io/acme/shop');
    expect(next).toBeEnabled();
  });

  it('prefills the image from ?target=', async () => {
    mockBackend();
    renderApp(`#/new?target=${encodeURIComponent(QUICKPIZZA)}`);
    expect(await screen.findByDisplayValue('ghcr.io/grafana/quickpizza-local')).toBeInTheDocument();
    expect(screen.getByDisplayValue('latest')).toBeInTheDocument();
    expect(button('Continue →')).toBeEnabled();
  });

  it('switches between source types', async () => {
    mockBackend();
    renderApp('#/new');
    await userEvent.click(await screen.findByRole('button', { name: 'Running Endpoint' }));
    expect(screen.getByPlaceholderText('http://quickpizza:3333')).toBeInTheDocument();
    await userEvent.click(button('Git Repository'));
    expect(screen.getByPlaceholderText('https://github.com/org/repo')).toBeInTheDocument();
  });
});

describe('New Test: submit and approve', () => {
  it('asks ATLAS, then reviews and approves the plan', async () => {
    const fetchMock = mockBackend({
      'POST /api/v1/campaigns': () => reply(202, awaitingDetail),
      [`POST /api/v1/campaigns/${AWAITING_ID}/approve`]: () => reply(200, { ...awaitingDetail, related_campaign_ids: [] }),
    });
    renderApp(`#/new?target=${encodeURIComponent(QUICKPIZZA)}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Continue →' }));
    await userEvent.click(screen.getByText('Let ATLAS decide'));
    await userEvent.click(button('Ask ATLAS →'));

    await waitFor(() => expect(window.location.hash).toBe(`#/new/${AWAITING_ID}`));
    const created = bodyOf(callTo(fetchMock.mock.calls, 'POST', '/api/v1/campaigns'));
    expect(created.spec.target).toMatchObject({ type: 'docker_image', image: QUICKPIZZA });
    expect(created.intent).not.toBe('');

    // The coordinator validated the request: the stepper moves to the plan.
    await userEvent.click(await screen.findByRole('button', { name: 'Review →' }, SLOW));
    await userEvent.click(button('Run Test with This Plan'));
    await waitFor(() => expect(window.location.hash).toBe(`#/campaigns/${AWAITING_ID}/live`));
    expect(bodyOf(callTo(fetchMock.mock.calls, 'POST', `/campaigns/${AWAITING_ID}/approve`))).toEqual({ spec_version: awaitingDetail.spec_version });
    expect(await screen.findByText('Approved: provisioning the sandbox')).toBeInTheDocument();
  });

  it('fills the targets from a description, then sends the reviewed targets', async () => {
    const fetchMock = mockBackend({
      'POST /api/v1/requests/preview': () =>
        reply(200, { status: 'RESOLVED', specs: awaitingDetail.specs, field_sources: awaitingDetail.field_sources, clarification_questions: [] }),
      'POST /api/v1/campaigns': () => reply(202, awaitingDetail),
    });
    renderApp(`#/new?target=${encodeURIComponent(QUICKPIZZA)}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Continue →' }));
    await userEvent.type(screen.getByPlaceholderText(/QuickPizza serves pizza recommendations/), 'Find the capacity of GET / with p95 under 300 ms.');
    await userEvent.click(button('Fill from description →'));

    await userEvent.click(await screen.findByRole('button', { name: 'Validate reviewed targets →' }));
    await waitFor(() => expect(window.location.hash).toBe(`#/new/${AWAITING_ID}`));
    const preview = bodyOf(callTo(fetchMock.mock.calls, 'POST', '/requests/preview'));
    expect(preview.description).toBe('Find the capacity of GET / with p95 under 300 ms.');
    const created = bodyOf(callTo(fetchMock.mock.calls, 'POST', '/api/v1/campaigns'));
    expect(created.intent).toBe(''); // the reviewed spec replaces the description
    expect(created.spec.specs[0].slo.p95_latency_ms).toBe(300);
  });

  it('"Let ATLAS decide" sends the description to the agent and stays in that mode', async () => {
    const fetchMock = mockBackend({ 'POST /api/v1/campaigns': () => reply(202, awaitingDetail) });
    renderApp(`#/new?target=${encodeURIComponent(QUICKPIZZA)}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Continue →' }));
    await userEvent.click(screen.getByText('Let ATLAS decide'));
    await userEvent.type(screen.getByPlaceholderText(/QuickPizza serves pizza recommendations/), 'Find the capacity of GET / with p95 under 300 ms.');
    expect(screen.queryByRole('button', { name: /Fill from description/ })).not.toBeInTheDocument();
    await userEvent.click(button('Ask ATLAS →'));

    await waitFor(() => expect(window.location.hash).toBe(`#/new/${AWAITING_ID}`));
    expect(callTo(fetchMock.mock.calls, 'POST', '/requests/preview')).toBeUndefined();
    const created = bodyOf(callTo(fetchMock.mock.calls, 'POST', '/api/v1/campaigns'));
    expect(created.intent).toBe('Find the capacity of GET / with p95 under 300 ms.');
    expect(created.spec.specs).toBeUndefined(); // the agent reads the description; no form-filled spec
  });

  it('shows the coordinator error when creating fails, and stays on the form', async () => {
    mockBackend({ 'POST /api/v1/campaigns': () => apiError(422, 'VALIDATION_ERROR', 'health_path must start with /') });
    renderApp(`#/new?target=${encodeURIComponent(QUICKPIZZA)}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Continue →' }));
    await userEvent.click(screen.getByText('Let ATLAS decide'));
    await userEvent.click(button('Ask ATLAS →'));
    expect(await screen.findByText('VALIDATION_ERROR: health_path must start with /')).toBeInTheDocument();
    expect(window.location.hash).toBe(`#/new?target=${encodeURIComponent(QUICKPIZZA)}`);
  });
});
