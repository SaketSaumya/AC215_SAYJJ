import { describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { ApiError } from '../../src/api/client';
import { useEvents, usePoll } from '../../src/api/hooks';
import { mockFetch, reply } from '../helpers';

describe('usePoll', () => {
  it('starts loading, then holds the data', async () => {
    const fetcher = vi.fn().mockResolvedValue({ n: 1 });
    const { result } = renderHook(() => usePoll(fetcher, null, []));
    expect(result.current.loading).toBe(true);
    expect(result.current.data).toBeUndefined();
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toEqual({ n: 1 });
    expect(result.current.error).toBeUndefined();
  });

  it('exposes an ApiError and wraps other errors', async () => {
    const apiError = new ApiError(500, 'INTERNAL', 'boom');
    const { result } = renderHook(() => usePoll(() => Promise.reject(apiError), null, []));
    await waitFor(() => expect(result.current.error).toBe(apiError));

    const { result: other } = renderHook(() => usePoll(() => Promise.reject(new Error('weird')), null, []));
    await waitFor(() => expect(other.current.error?.code).toBe('UNKNOWN'));
    expect(other.current.loading).toBe(false);
  });

  it('polls again after the interval and clears an earlier error', async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn().mockRejectedValueOnce(new ApiError(0, 'NETWORK', 'down')).mockResolvedValue('up');
    const { result } = renderHook(() => usePoll(fetcher, 1000, []));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(result.current.error?.code).toBe('NETWORK');
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(result.current.data).toBe('up');
    expect(result.current.error).toBeUndefined();
  });

  it('drops old data when the subject changes', async () => {
    const fetcher = vi.fn((id: string) => Promise.resolve(`data-${id}`));
    const { result, rerender } = renderHook(({ id }) => usePoll(() => fetcher(id), null, [id]), { initialProps: { id: 'a' } });
    await waitFor(() => expect(result.current.data).toBe('data-a'));
    rerender({ id: 'b' });
    expect(result.current.data).toBeUndefined();
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.data).toBe('data-b'));
  });

  it('refresh fetches again on demand', async () => {
    let n = 0;
    const { result } = renderHook(() => usePoll(() => Promise.resolve(++n), null, []));
    await waitFor(() => expect(result.current.data).toBe(1));
    await act(() => result.current.refresh());
    expect(result.current.data).toBe(2);
  });

  it('stops polling after unmount', async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn().mockResolvedValue(1);
    const { unmount } = renderHook(() => usePoll(fetcher, 1000, []));
    await act(() => vi.advanceTimersByTimeAsync(0));
    unmount();
    await vi.advanceTimersByTimeAsync(5000);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});

describe('useEvents', () => {
  it('appends new events using the last sequence number', async () => {
    vi.useFakeTimers();
    const pages = [
      { items: [{ seq: 1, type: 'campaign.created' }, { seq: 2, type: 'plan.ready' }], last_seq: 2 },
      { items: [], last_seq: 2 },
      { items: [{ seq: 3, type: 'experiment.started' }], last_seq: 3 },
    ];
    const fetchMock = mockFetch({ '/api/v1/campaigns/c1/events': () => reply(200, pages.shift() ?? { items: [], last_seq: 3 }) });
    const { result } = renderHook(() => useEvents('c1', true, 100));

    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(result.current.map(e => e.seq)).toEqual([1, 2]);
    await act(() => vi.advanceTimersByTimeAsync(200));
    expect(result.current.map(e => e.seq)).toEqual([1, 2, 3]);
    expect(String(fetchMock.mock.calls[1][0])).toContain('after=2');
  });

  it('does nothing without a campaign and survives fetch failures', async () => {
    const fetchMock = mockFetch({ '/api/v1/campaigns/c2/events': () => reply(503, 'down') });
    const { result: none } = renderHook(() => useEvents(undefined, true));
    expect(none.current).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();

    const { result } = renderHook(() => useEvents('c2', false));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(result.current).toEqual([]);
  });
});
