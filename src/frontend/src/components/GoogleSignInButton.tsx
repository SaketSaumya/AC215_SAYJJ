// "Sign in with Google" from Google Identity Services (ID-token flow, Google's sign-in popup).
// Each attempt carries a nonce from the coordinator (GET /auth/nonce), which also sets it in a short-lived HttpOnly
// cookie; the coordinator accepts the ID token only if its nonce matches that cookie. The nonce is refreshed after a
// refused attempt and before the cookie's 5 minutes run out.
import { useEffect, useRef, useState } from 'react';
import { platformApi } from '../api/campaigns';

interface CredentialResponse {
  credential?: string;
}

interface GoogleIdentity {
  initialize: (config: Record<string, unknown>) => void;
  renderButton: (parent: HTMLElement, options: Record<string, unknown>) => void;
  disableAutoSelect: () => void;
}

declare global {
  interface Window {
    google?: { accounts?: { id?: GoogleIdentity } };
  }
}

const GSI_SRC = 'https://accounts.google.com/gsi/client';
const NONCE_REFRESH_MS = 4 * 60 * 1000; // the nonce cookie lasts 300 s

let script: Promise<GoogleIdentity> | null = null;

function loadGoogleIdentity(): Promise<GoogleIdentity> {
  const ready = window.google?.accounts?.id;
  if (ready) return Promise.resolve(ready);
  script ??= new Promise((resolve, reject) => {
    const tag = document.createElement('script');
    tag.src = GSI_SRC;
    tag.async = true;
    tag.onload = () => {
      const id = window.google?.accounts?.id;
      if (id) resolve(id);
      else reject(new Error('Google sign-in did not load'));
    };
    tag.onerror = () => {
      script = null;
      tag.remove();
      reject(new Error('Google sign-in could not be loaded'));
    };
    document.head.appendChild(tag);
  });
  return script;
}

export function GoogleSignInButton({
  clientId,
  dark,
  width,
  onCredential,
}: {
  clientId: string;
  dark: boolean;
  width: number;
  onCredential: (credential: string) => Promise<boolean>; // true: signed in
}) {
  const host = useRef<HTMLDivElement>(null);
  const handler = useRef(onCredential);
  handler.current = onCredential;
  const mounted = useRef(true);
  const [attempt, setAttempt] = useState(0); // a new value fetches a new nonce
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    mounted.current = true;
    const timer = window.setInterval(() => setAttempt(n => n + 1), NONCE_REFRESH_MS);
    return () => {
      mounted.current = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const [{ nonce }, id] = await Promise.all([platformApi.signInNonce(), loadGoogleIdentity()]);
        if (!live || !host.current) return;
        id.initialize({
          client_id: clientId,
          nonce,
          context: 'signin',
          ux_mode: 'popup',
          auto_select: false,
          // Google's popup, not FedCM: in a browser that exposes FedCM but cannot complete it (seen in an embedded
          // Chromium), the FedCM button fails silently and gives the page no error to show. The popup works wherever
          // popups opened by a click are allowed. One Tap, which requires FedCM in Chrome, is not used.
          use_fedcm_for_button: false,
          callback: async (response: CredentialResponse) => {
            const ok = response.credential ? await handler.current(response.credential) : false;
            if (!ok && mounted.current) setAttempt(n => n + 1);
          },
        });
        host.current.replaceChildren();
        id.renderButton(host.current, {
          type: 'standard',
          theme: dark ? 'filled_black' : 'outline',
          size: 'large',
          text: 'signin_with',
          shape: 'rectangular',
          logo_alignment: 'center',
          width: Math.min(width, 400), // Google's maximum
        });
        setProblem(null);
      } catch (e) {
        if (live) setProblem(e instanceof Error ? e.message : 'Google sign-in is unavailable');
      }
    })();
    return () => {
      live = false;
    };
  }, [clientId, dark, width, attempt]);

  return (
    <div style={{ width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
      <div ref={host} style={{ minHeight: 44, display: 'flex', justifyContent: 'center' }} />
      {problem && (
        <div role="alert" style={{ fontSize: 12, color: 'var(--atlas-bad)', textAlign: 'center' }}>
          {problem}.{' '}
          <button type="button" className="btn-ghost" style={{ padding: '2px 10px', fontSize: 12 }} onClick={() => setAttempt(n => n + 1)}>
            Try again
          </button>
        </div>
      )}
    </div>
  );
}
