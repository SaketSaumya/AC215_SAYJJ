import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from './client';
import { campaignsApi } from './campaigns';
import type { AtlasEvent } from './types';

export interface Poll<T> {
  data: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  refresh: () => Promise<void>;
}

/** Fetch now, then again every `intervalMs` (null: once). Restarts when `deps` (JSON-compared) or the interval change. */
export function usePoll<T>(fetcher: () => Promise<T>, intervalMs: number | null, deps: unknown[]): Poll<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError>();
  const [loading, setLoading] = useState(true);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const generation = useRef(0);

  const run = useCallback(async (gen: number) => {
    try {
      const value = await fetcherRef.current();
      if (gen === generation.current) {
        setData(value);
        setError(undefined);
      }
    } catch (e) {
      if (gen === generation.current) setError(e instanceof ApiError ? e : new ApiError(0, 'UNKNOWN', String(e)));
    } finally {
      if (gen === generation.current) setLoading(false);
    }
  }, []);

  const key = JSON.stringify(deps);
  const keyRef = useRef<string | undefined>(undefined);

  useEffect(() => {
    const gen = ++generation.current;
    if (keyRef.current !== key) {
      // New subject (e.g. another campaign): drop the old data. A changed interval alone keeps it.
      keyRef.current = key;
      setLoading(true);
      setData(undefined);
      setError(undefined);
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    const loop = async () => {
      await run(gen);
      if (gen === generation.current && intervalMs) timer = setTimeout(loop, intervalMs);
    };
    loop();
    return () => {
      generation.current++;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, intervalMs]);

  const refresh = useCallback(() => run(generation.current), [run]);
  return { data, error, loading, refresh };
}

/** The campaign's event stream, polled incrementally with ?after=<last seq> (the frontend timeline). */
export function useEvents(campaignId: string | undefined, live: boolean, intervalMs = 1500) {
  const [events, setEvents] = useState<AtlasEvent[]>([]);
  const lastSeq = useRef(0);

  useEffect(() => {
    setEvents([]);
    lastSeq.current = 0;
  }, [campaignId]);

  useEffect(() => {
    if (!campaignId) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const page = await campaignsApi.events(campaignId, lastSeq.current);
        if (!alive) return;
        if (page.items.length) {
          lastSeq.current = page.last_seq;
          setEvents(prev => [...prev, ...page.items]);
        }
      } catch {
        /* the offline banner reports connectivity */
      }
      if (alive && live) timer = setTimeout(tick, intervalMs);
    };
    tick();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
  }, [campaignId, live, intervalMs]);

  return events;
}
