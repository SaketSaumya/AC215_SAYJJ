// Screens rendered inside the whole app (routing, session, layout) against recorded coordinator responses.
import { describe, expect, it, vi } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { FINISHED_ID, apiError, mockBackend, renderApp, reply } from '../helpers';

const SLOW = { timeout: 3000 };

describe('sign-in and layout', () => {
  it('signs in with the development form and lands on Services', async () => {
    const fetchMock = mockBackend({ 'POST /api/v1/auth/dev-login': () => reply(200, { id: 'remi@atlas.local', email: 'remi@atlas.local', role: 'user' }) });
    renderApp('#/', { signedIn: false });
    const email = await screen.findByPlaceholderText('dev@atlas.local'); // prefilled with the default dev user
    await userEvent.clear(email);
    await userEvent.type(email, 'Remi@atlas.local');
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByRole('heading', { name: 'Services' }, SLOW)).toBeInTheDocument();
    const login = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/auth/dev-login'));
    expect(JSON.parse(String(login?.[1]?.body))).toEqual({ email: 'remi@atlas.local' });
    expect(JSON.parse(localStorage.getItem('atlas-session')!).email).toBe('remi@atlas.local');
  });

  it('shows the offline banner when the coordinator is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    renderApp('#/');
    expect(await screen.findByText(/Coordinator offline/)).toBeInTheDocument();
    expect(await screen.findByText(/Campaigns: The coordinator is not reachable/)).toBeInTheDocument();
  });

  it('shows a not-found page for an unknown route', async () => {
    mockBackend();
    renderApp('#/nowhere');
    expect(await screen.findByText('Page not found')).toBeInTheDocument();
  });

  it('renders the settings and about pages', async () => {
    mockBackend();
    renderApp('#/settings');
    expect(await screen.findByRole('heading', { name: /settings/i })).toBeInTheDocument();
    window.location.hash = '#/about';
    expect(await screen.findByRole('heading', { name: /breaking point/i })).toBeInTheDocument();
  });

  it('shows the about page before sign-in', async () => {
    mockBackend();
    renderApp('#/about', { signedIn: false });
    expect(await screen.findByRole('heading', { name: /breaking point/i })).toBeInTheDocument();
  });

  it('no longer has a secrets page', async () => {
    mockBackend();
    renderApp('#/secrets');
    expect(await screen.findByText('Page not found')).toBeInTheDocument();
  });
});

describe('Services (Home)', () => {
  it('shows the empty state when no campaign exists', async () => {
    mockBackend({ '/api/v1/campaigns': () => reply(200, { items: [], next_cursor: null }), '/api/v1/targets': () => reply(200, { items: [] }) });
    renderApp('#/');
    expect(await screen.findByText('No services tested yet')).toBeInTheDocument();
    expect(screen.getByText(/no runs yet/)).toBeInTheDocument();
  });

  it('lists the tested service with its measured capacity', async () => {
    mockBackend();
    renderApp('#/');
    expect(await screen.findByText('quickpizza-local')).toBeInTheDocument();
    expect(screen.getAllByText('312.5 req/s').length).toBeGreaterThan(0);
    expect(screen.queryByText('No services tested yet')).not.toBeInTheDocument();
  });

  it('shows the API error instead of an empty list', async () => {
    mockBackend({ '/api/v1/campaigns': () => apiError(500, 'INTERNAL', 'database down') });
    renderApp('#/');
    expect(await screen.findByText('Campaigns: INTERNAL: database down')).toBeInTheDocument();
  });

  it('opens the campaign results from a service row', async () => {
    mockBackend();
    renderApp('#/');
    await userEvent.click(await screen.findByText('quickpizza-local'));
    expect(window.location.hash).toBe(`#/campaigns/${FINISHED_ID}`);
  });
});

describe('History', () => {
  it('lists every run with its capacity', async () => {
    mockBackend();
    renderApp('#/history');
    expect(await screen.findByRole('heading', { name: 'History' })).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText(/312\.5/).length).toBeGreaterThan(0), SLOW);
  });

  it('shows the API error', async () => {
    mockBackend({ '/api/v1/campaigns': () => apiError(503, 'HTTP_503', 'unavailable') });
    renderApp('#/history');
    expect(await screen.findByText('Campaigns: The coordinator is not reachable.')).toBeInTheDocument();
  });
});

describe('Results', () => {
  it('shows the verdict of a finished campaign and every tab', async () => {
    mockBackend();
    renderApp(`#/campaigns/${FINISHED_ID}`);
    expect(await screen.findByText(/Capacity ≈ 312\.5 req\/s/, undefined, SLOW)).toBeInTheDocument();
    for (const tab of ['Endpoints', 'Metrics', 'Sandbox', 'Logs', 'History', 'Overview']) {
      await userEvent.click(screen.getByRole('button', { name: tab }));
    }
    expect(screen.getByText(/Capacity ≈ 312\.5 req\/s/)).toBeInTheDocument();
  });

  it('reports a campaign that does not exist', async () => {
    mockBackend();
    renderApp('#/campaigns/missing');
    expect(await screen.findByText(/NOT_FOUND/)).toBeInTheDocument();
  });

  it('shows the live view of a campaign', async () => {
    mockBackend();
    renderApp(`#/campaigns/${FINISHED_ID}/live`);
    expect(await screen.findAllByText(/quickpizza-local/, undefined, SLOW)).not.toHaveLength(0);
  });
});
