// Polls the coordinator's /readyz so every screen can show an offline banner instead of empty data.
import { createContext, useContext, type ReactNode } from 'react';
import { usePoll } from '../api/hooks';
import { platformApi } from '../api/campaigns';
import type { Readiness } from '../api/types';

interface ApiStatus {
  online: boolean | null; // null until the first check returns
  ready?: Readiness;
}

const Ctx = createContext<ApiStatus>({ online: null });

export function ApiStatusProvider({ children }: { children: ReactNode }) {
  const poll = usePoll(platformApi.ready, 8000, []);
  const online = poll.loading && !poll.data && !poll.error ? null : !!poll.data && !poll.error;
  return <Ctx.Provider value={{ online, ready: poll.data }}>{children}</Ctx.Provider>;
}

export const useApiStatus = () => useContext(Ctx);
