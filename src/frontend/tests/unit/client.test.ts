import { describe, expect, it, vi } from 'vitest';
import { ApiError, http, setApiIdentity, setSignedOutHandler } from '../../src/api/client';
import { mockFetch, reply } from '../helpers';

/** The ApiError a request fails with (the test fails if it succeeds). */
const failure = (request: Promise<unknown>) =>
  request.then(() => { throw new Error('expected the request to fail'); }, (e: ApiError) => e);

describe('http client', () => {
  it('returns parsed JSON on success and sends JSON bodies', async () => {
    const fetchMock = mockFetch({ 'POST /api/v1/campaigns': () => reply(201, { id: 'c1' }) });
    const result = await http.post<{ id: string }>('/api/v1/campaigns', { intent: 'x' });
    expect(result).toEqual({ id: 'c1' });
    const [, init] = fetchMock.mock.calls[0];
    expect(init?.method).toBe('POST');
    expect(init?.body).toBe(JSON.stringify({ intent: 'x' }));
    expect((init?.headers as Record<string, string>)['Content-Type']).toBe('application/json');
    expect(init?.credentials).toBe('same-origin');
  });

  it('returns null for an empty body', async () => {
    mockFetch({ 'DELETE /x': () => reply(204) });
    await expect(http.del('/x')).resolves.toBeNull();
  });

  it('sends development identity headers when set', async () => {
    const fetchMock = mockFetch({ '/api/v1/me': () => reply(200, {}) });
    setApiIdentity({ userId: 'u1', role: 'admin' });
    await http.get('/api/v1/me');
    const headers = fetchMock.mock.calls[0][1]?.headers as Record<string, string>;
    expect(headers['X-Dev-User']).toBe('u1');
    expect(headers['X-Dev-Role']).toBe('admin');
    setApiIdentity({});
  });

  it('turns the coordinator error envelope into an ApiError', async () => {
    mockFetch({
      '/bad': () => reply(422, { error: { code: 'VALIDATION_ERROR', message: 'bad path', details: { field: 'path' } } }),
    });
    const error = await failure(http.get('/bad'));
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: 'VALIDATION_ERROR', message: 'bad path', details: { field: 'path' } });
    expect(error.offline).toBe(false);
  });

  it('joins FastAPI validation messages', async () => {
    mockFetch({ '/v': () => reply(422, { detail: [{ msg: 'a missing' }, { msg: 'b too big' }] }) });
    await expect(http.get('/v')).rejects.toMatchObject({ code: 'HTTP_422', message: 'a missing; b too big' });
  });

  it('keeps a non-JSON error body as the message', async () => {
    mockFetch({ '/gw': () => reply(502, '<html>Bad gateway</html>') });
    const error = await failure(http.get('/gw'));
    expect(error.message).toBe('<html>Bad gateway</html>');
    expect(error.offline).toBe(true);
  });

  it('reports a network failure as an offline NETWORK error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    const error = await failure(http.get('/readyz'));
    expect(error).toMatchObject({ status: 0, code: 'NETWORK' });
    expect(error.offline).toBe(true);
  });

  it('calls the signed-out handler on NOT_SIGNED_IN, except for sign-in calls', async () => {
    const onSignedOut = vi.fn();
    setSignedOutHandler(onSignedOut);
    const envelope = { error: { code: 'NOT_SIGNED_IN', message: 'sign in' } };
    mockFetch({ '/api/v1/campaigns': () => reply(401, envelope), '/api/v1/auth/google': () => reply(401, envelope) });

    await expect(http.get('/api/v1/campaigns')).rejects.toBeInstanceOf(ApiError);
    expect(onSignedOut).toHaveBeenCalledTimes(1);
    await expect(http.post('/api/v1/auth/google', {})).rejects.toBeInstanceOf(ApiError);
    expect(onSignedOut).toHaveBeenCalledTimes(1);
    setSignedOutHandler(null);
  });

  it('sends a Blob as an octet stream', async () => {
    const fetchMock = mockFetch({ 'POST /api/v1/uploads': () => reply(200, { upload_id: 'u' }) });
    const blob = new Blob(['openapi: 3.0.0']);
    await http.post('/api/v1/uploads', blob);
    const init = fetchMock.mock.calls[0][1];
    expect(init?.body).toBe(blob);
    expect((init?.headers as Record<string, string>)['Content-Type']).toBe('application/octet-stream');
  });
});
