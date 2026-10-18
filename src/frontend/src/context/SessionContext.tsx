// Development sign-in (the coordinator's MS2 auth: X-Dev-User / X-Dev-Role headers, api/deps.py).
// The default dev user is sent without headers, so campaigns created with curl/tests show up here too.
import { createContext, useContext, useState, type ReactNode } from 'react';
import { setApiIdentity } from '../api/client';
import { platformApi } from '../api/campaigns';
import type { User } from '../api/types';

export const DEV_EMAIL = 'dev@atlas.local';

export interface Session {
  email: string;
  userId?: string; // undefined = the coordinator's default dev user
  role: 'user' | 'admin';
  user?: User;
}

interface SessionValue {
  session: Session | null;
  signIn: (email: string) => Promise<{ online: boolean }>;
  signOut: () => void;
  setRole: (role: 'user' | 'admin') => void;
}

const STORAGE_KEY = 'atlas-session';

function load(): Session | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

function save(session: Session | null) {
  try {
    if (session) localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* private mode: the session lasts for this tab */
  }
}

const Ctx = createContext<SessionValue>({
  session: null,
  signIn: async () => ({ online: false }),
  signOut: () => {},
  setRole: () => {},
});

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(load);
  // Set synchronously so the first requests of child components already carry the identity.
  setApiIdentity({ userId: session?.userId, role: session?.role === 'admin' ? 'admin' : undefined });

  const update = (next: Session | null) => {
    save(next);
    setApiIdentity({ userId: next?.userId, role: next?.role === 'admin' ? 'admin' : undefined });
    setSession(next);
  };

  const signIn = async (email: string) => {
    const clean = email.trim().toLowerCase() || DEV_EMAIL;
    const next: Session = { email: clean, userId: clean === DEV_EMAIL ? undefined : clean, role: 'user' };
    setApiIdentity({ userId: next.userId });
    try {
      next.user = await platformApi.devLogin(clean);
      next.email = next.user.email;
      update(next);
      return { online: true };
    } catch {
      update(next);
      return { online: false };
    }
  };

  return (
    <Ctx.Provider
      value={{
        session,
        signIn,
        signOut: () => update(null),
        setRole: role => session && update({ ...session, role }),
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export const useSession = () => useContext(Ctx);
