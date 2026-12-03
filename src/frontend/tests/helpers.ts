import { vi } from 'vitest';
import { render } from '@testing-library/react';
import { createElement } from 'react';
import App from '../src/App';
import finished from './fixtures/finished-campaign.json';
import awaiting from './fixtures/awaiting-approval.json';

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;

/** A JSON (or text) Response, as the coordinator would send it. */
export function reply(status: number, body?: unknown): Response {
  const text = body === undefined ? '' : typeof body === 'string' ? body : JSON.stringify(body);
  return new Response(text || null, { status, statusText: status >= 400 ? 'Error' : 'OK' });
}

export const apiError = (status: number, code: string, message: string) => reply(status, { error: { code, message } });

/** Replace global fetch with a mock that answers by "METHOD /path" or "/path" (query ignored). Unmatched paths answer 404. */
export function mockFetch(routes: Record<string, Handler>) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const path = url.split('?')[0];
    const handler = routes[`${init?.method ?? 'GET'} ${path}`] ?? routes[path];
    return handler ? handler(init, url) : apiError(404, 'NOT_FOUND', `no route ${path}`);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

// Responses recorded from a real coordinator (stubbed agents and harness): one finished capacity campaign and one
// campaign waiting for approval. Keys use CID for the campaign id.
function fixtureRoutes(fixture: Record<string, unknown>, id: string): Record<string, Handler> {
  return Object.fromEntries(
    Object.entries(fixture).map(([path, body]) => [
      path.replace('CID', id),
      path.endsWith('/events') ? (_init: unknown, url: string) => reply(200, eventsAfter(body as EventPage, url)) : () => reply(200, body),
    ]),
  );
}

type EventPage = { items: { seq: number }[]; last_seq: number };

/** Like the coordinator, answer only the events after ?after=<seq>. */
function eventsAfter(page: EventPage, url: string): EventPage {
  const after = Number(new URL(url, 'http://x').searchParams.get('after') ?? 0);
  return { items: page.items.filter(e => e.seq > after), last_seq: page.last_seq };
}

export const FINISHED_ID = 'c-finished';
export const AWAITING_ID = 'c-awaiting';
export const fixtures = { finished, awaiting };

/** The recorded backend, with per-test overrides. GET /campaigns?status=ACTIVE (the sidebar) answers no campaigns. */
export function mockBackend(overrides: Record<string, Handler> = {}) {
  const list = (finished as Record<string, unknown>)['/api/v1/campaigns'];
  return mockFetch({
    ...fixtureRoutes(finished, FINISHED_ID),
    ...fixtureRoutes(awaiting, AWAITING_ID),
    '/api/v1/campaigns': (_init, url) => reply(200, url.includes('status=ACTIVE') ? { items: [], next_cursor: null } : list),
    '/api/v1/targets/endpoints': () => reply(200, { items: [], next_cursor: null }),
    ...overrides,
  });
}

/** Render the whole app at a hash route, signed in as the development user unless `signedIn` is false. */
export function renderApp(hash = '#/', { signedIn = true } = {}) {
  if (signedIn) localStorage.setItem('atlas-session', JSON.stringify({ email: 'dev@atlas.local', role: 'user' }));
  window.location.hash = hash;
  return render(createElement(App));
}
