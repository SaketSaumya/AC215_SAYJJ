// Who is signed in. The coordinator says which sign-in it expects (GET /auth/config):
// - dev: development sign-in. The email becomes X-Dev-User and "Act as admin" sends X-Dev-Role (api/deps.py). The
//   default dev user is sent without headers, so campaigns created with curl/tests show up here too. The session is
//   kept in localStorage.
// - google: Google sign-in. The coordinator keeps the session in an HttpOnly cookie, so the browser stores nothing;
//   GET /me says who is signed in and with which role.
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { setApiIdentity, setSignedOutHandler } from '../api/client';
import { platformApi } from '../api/campaigns';
import type { AuthMode, User } from '../api/types';

export const DEV_EMAIL = 'dev@atlas.local';

export interface Session {
  email: string;
  userId?: string; // dev: undefined = the coordinator's default dev user
  role: 'user' | 'admin';
  user?: User;
}

interface SessionValue {
  mode: AuthMode | null; // null until the coordinator has answered
  googleClientId: string | null;
  session: Session | null;
  ended: boolean; // google: the coordinator ended the session (expired, idle or revoked)
  signIn: (email: string) => Promise<{ online: boolean }>; // dev
  signInWithGoogle: (credential: string) => Promise<void>; // google: throws ApiError when refused
  signOut: () => Promise<void>;
  setRole: (role: 'user' | 'admin') => void; // dev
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

function fromUser(user: User): Session {
  return { email: user.email, userId: user.id, role: user.role === 'admin' ? 'admin' : 'user', user };
}

function identityFor(mode: AuthMode | null, session: Session | null) {
  if (mode !== 'dev') return {}; // google: the cookie identifies the user; nothing is sent before the mode is known
  return { userId: session?.userId, role: session?.role === 'admin' ? 'admin' : undefined };
}

const Ctx = createContext<SessionValue>({
  mode: null,
  googleClientId: null,
  session: null,
  ended: false,
  signIn: async () => ({ online: false }),
  signInWithGoogle: async () => {},
  signOut: async () => {},
  setRole: () => {},
});

export function SessionProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<AuthMode | null>(null);
  const [googleClientId, setGoogleClientId] = useState<string | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [ended, setEnded] = useState(false);
  // Set synchronously so the first requests of child components already carry the identity.
  setApiIdentity(identityFor(mode, session));

  useEffect(() => {
    let live = true;
    (async () => {
      let config;
      try {
        config = await platformApi.authConfig();
      } catch {
        // Coordinator unreachable: retain development sign-in; API-backed screens still report connection failures.
        if (live) {
          setSession(load());
          setMode('dev');
        }
        return;
      }
      if (config.mode === 'google') {
        save(null); // a development session from before the switch must not linger
        let user: User | null = null;
        try {
          user = await platformApi.me();
        } catch {
          /* no session yet: Login */
        }
        if (!live) return;
        setGoogleClientId(config.google_client_id);
        setSession(user ? fromUser(user) : null);
        setMode('google');
      } else if (live) {
        setSession(load());
        setMode('dev');
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (mode !== 'google') return;
    setSignedOutHandler(() => {
      setSession(current => {
        if (current) setEnded(true);
        return null;
      });
    });
    return () => setSignedOutHandler(null);
  }, [mode]);

  const update = (next: Session | null) => {
    if (mode === 'dev') save(next);
    setApiIdentity(identityFor(mode, next));
    setSession(next);
  };

  const signIn = async (email: string) => {
    const clean = email.trim().toLowerCase() || DEV_EMAIL;
    const next: Session = { email: clean, userId: clean === DEV_EMAIL ? undefined : clean, role: 'user' };
    setApiIdentity(identityFor('dev', next));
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

  const signInWithGoogle = async (credential: string) => {
    const user = await platformApi.googleSignIn(credential);
    setEnded(false);
    update(fromUser(user));
  };

  const signOut = async () => {
    if (mode === 'google') {
      try {
        await platformApi.logout();
      } catch {
        /* the cookie is HttpOnly, so only the coordinator can end the session; it also ends on its own */
      }
    }
    setEnded(false);
    update(null);
  };

  return (
    <Ctx.Provider
      value={{
        mode,
        googleClientId,
        session,
        ended,
        signIn,
        signInWithGoogle,
        signOut,
        setRole: role => mode === 'dev' && session && update({ ...session, role }),
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export const useSession = () => useContext(Ctx);
