import { useState, useRef, useCallback, useEffect } from 'react';
import { ApiError } from '../api/client';
import { GoogleSignInButton } from '../components/GoogleSignInButton';
import { Atlas } from '../components/Atlas';
import { AppearancePopover } from '../components/AppearancePopover';
import { useTheme } from '../context/ThemeContext';
import { DEV_EMAIL, useSession } from '../context/SessionContext';
import { useToast } from '../context/ToastContext';
import { paths } from '../lib/router';
import type { HealthStatus } from '../lib/campaign';

// Sign-in, as the coordinator expects it (GET /auth/config):
// - google: the "Sign in with Google" button; the coordinator checks the ID token and starts a session cookie.
// - dev: development sign-in. The email becomes the coordinator's X-Dev-User; the password is not checked.
//   dev@atlas.local is the coordinator's seeded user.
// The mascot follows the cursor, looks at the Google button when it is hovered, shuts its eyes while a password is
// shown, strains while the sign-in is checked, and cheers when it succeeds.

// The coordinator's refusals (docs/design/api.md), in words for the person signing in.
const SIGN_IN_ERRORS: Record<string, string> = {
  SIGN_IN_NOT_ALLOWED: 'This Google account is not allowed to use ATLAS. Ask an administrator to add it.',
  EMAIL_NOT_VERIFIED: 'Google has not verified this account\'s email address.',
  EMAIL_IN_USE: 'Another ATLAS account already uses this email address.',
  INVALID_TOKEN: 'Google sign-in could not be confirmed. Try again.',
  TOO_MANY_REQUESTS: 'Too many sign-in attempts. Wait a minute and try again.',
  SIGN_IN_UNAVAILABLE: 'Google cannot be reached right now. Try again shortly.',
  CROSS_SITE_REQUEST: 'This page is not one ATLAS accepts sign-ins from.',
};

function signInError(e: unknown): string {
  if (e instanceof ApiError) return SIGN_IN_ERRORS[e.code] ?? (e.offline ? 'The coordinator is not reachable.' : e.message);
  return 'Sign-in failed. Try again.';
}

type Phase = 'idle' | 'checking' | 'done' | 'error';

export function Login({ onLogin }: { onLogin: () => void }) {
  const { mode, googleClientId, ended, signIn, signInWithGoogle } = useSession();
  const [googleError, setGoogleError] = useState<string | null>(null);
  const toast = useToast();
  const { colors, dark } = useTheme();
  const [email, setEmail] = useState(DEV_EMAIL);
  const [password, setPassword] = useState('');
  const [phase, setPhase] = useState<Phase>('idle');
  const [showPassword, setShowPassword] = useState(false);
  const [eyeOffset, setEyeOffset] = useState({ x: 0, y: 0 });
  const [eyeIntensity, setEyeIntensity] = useState(0);
  const [focus, setFocus] = useState<'google' | 'email' | 'password' | null>(null);
  const mascotRef = useRef<HTMLDivElement>(null);
  const targetRef = useRef<HTMLDivElement>(null);

  const lookAt = useCallback((x: number, y: number) => {
    if (!mascotRef.current) return;
    const rect = mascotRef.current.getBoundingClientRect();
    // the face sits about two thirds of the way down the drawing
    const dx = x - (rect.left + rect.width / 2);
    const dy = y - (rect.top + rect.height * 0.64);
    const dist = Math.hypot(dx, dy);
    const track = Math.min(dist / (Math.max(window.innerWidth, window.innerHeight) * 0.45), 1);
    const angle = Math.atan2(dy, dx);
    setEyeOffset({ x: Math.cos(angle) * 5 * track, y: Math.sin(angle) * 5 * track });
    const near = Math.max(0, 1 - dist / 420);
    setEyeIntensity(near * near);
  }, []);

  // While the Google button or a field has focus, the mascot looks at it instead of the cursor
  useEffect(() => {
    if (!focus || !targetRef.current) return;
    const r = targetRef.current.getBoundingClientRect();
    lookAt(r.left + r.width / 2, r.top + r.height / 2);
  }, [focus, lookAt]);

  const finish = async (address: string) => {
    setPhase('checking');
    const { online } = await signIn(address);
    setPhase('done');
    if (!online) toast('Signed in offline: the coordinator is not reachable', 'var(--atlas-warn)');
    setTimeout(() => onLogin(), 900);
  };

  const finishGoogle = async (credential: string) => {
    setPhase('checking');
    setGoogleError(null);
    try {
      await signInWithGoogle(credential);
    } catch (e) {
      setGoogleError(signInError(e));
      setPhase('error');
      return false;
    }
    setPhase('done');
    setTimeout(() => onLogin(), 900);
    return true;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (phase !== 'checking' && phase !== 'done') finish(email);
  };

  const status: HealthStatus = phase === 'done' ? 'healthy' : phase === 'checking' ? 'running' : phase === 'error' ? 'warning' : 'idle';
  const firstName = email.split('@')[0].split(/[._-]/)[0];
  const speech =
    phase === 'done' ? 'Welcome in! Let\'s go find some breaking points.'
      : phase === 'checking' ? 'Checking with the coordinator…'
        : phase === 'error' ? 'Hmm, that didn\'t work. Have another go?'
          : showPassword ? 'Not peeking, promise!'
            : ended ? 'Your session ended. Sign in again and we\'ll pick up where you left off.'
              : focus === 'google' ? 'Yes, that one! Sign in with Google.'
                : focus === 'email' && firstName && email !== DEV_EMAIL ? `Nice to meet you, ${firstName}!`
                  : focus === 'password' ? 'Any password works in development.'
                    : eyeIntensity > 0.5 ? 'Oh, hello there!'
                      : 'Hi, I\'m ATLAS. I carry the load so your users don\'t have to.';

  const track = (name: 'google' | 'email' | 'password') => ({
    onMouseEnter: () => setFocus(name),
    onMouseLeave: () => setFocus(f => (f === name ? null : f)),
    onFocus: () => setFocus(name),
    onBlur: () => setFocus(f => (f === name ? null : f)),
  });

  return (
    <div
      className="atlas-paper"
      style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 'clamp(20px, 5vw, 48px) clamp(14px, 3vw, 24px) clamp(20px, 5vw, 48px) clamp(44px, 7vw, 64px)', boxSizing: 'border-box' }}
      onMouseMove={e => { if (!focus) lookAt(e.clientX, e.clientY); }}
    >
      <div className="atlas-holes" aria-hidden />
      <div style={{ position: 'fixed', bottom: 20, right: 24, zIndex: 200 }}>
        <AppearancePopover />
      </div>

      <div className="animate-page" style={{ display: 'flex', alignItems: 'center', gap: 'clamp(16px, 5vw, 56px)', flexWrap: 'wrap', justifyContent: 'center', maxWidth: 980, minWidth: 0, width: '100%' }}>
        {/* The mascot and what it says */}
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, width: 300, maxWidth: '100%' }}>
          <SpeechBubble text={speech} reserveLines={3} />
          <div ref={mascotRef} className="login-mascot">
            <Atlas
              size="hero"
              status={status}
              pulse={phase === 'checking'}
              eyeOffset={showPassword ? undefined : eyeOffset}
              eyeIntensity={showPassword ? 0 : Math.max(eyeIntensity, focus === 'google' ? 0.7 : 0)}
              eyesClosed={showPassword}
            />
          </div>
        </div>

        {/* The sign-in sheet */}
        <div className="atlas-card" style={{ width: 380, maxWidth: '100%', boxSizing: 'border-box', padding: 'clamp(22px, 5vw, 34px) clamp(20px, 5vw, 34px) 28px', transform: 'rotate(0.4deg)' }}>
          <h1 style={{ margin: 0, fontSize: 52, lineHeight: 1, fontWeight: 700, letterSpacing: '0.04em', color: colors.text }}>
            <span className="squiggle">ATLAS</span>
          </h1>
          <p style={{ fontFamily: 'var(--font-hand)', fontSize: 24, color: colors.textMuted, margin: '16px 0 26px', lineHeight: 1.15 }}>
            Find the breaking point before your users do.
          </p>

          {mode === 'google' ? (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
              {googleError && (
                <div role="alert" style={{ fontSize: 13, color: 'var(--atlas-bad)', textAlign: 'center', lineHeight: 1.5 }}>
                  {googleError}
                </div>
              )}
              {googleClientId ? (
                <div ref={focus === 'google' ? targetRef : undefined} {...track('google')} style={{ width: '100%', padding: 4 }}>
                  <GoogleSignInButton clientId={googleClientId} dark={dark} width={300} onCredential={finishGoogle} />
                </div>
              ) : (
                <div role="alert" style={{ fontSize: 13, color: 'var(--atlas-bad)' }}>Google sign-in is not configured on this deployment.</div>
              )}
              <div style={{ fontSize: 12, color: colors.textMuted, textAlign: 'center' }}>
                {phase === 'checking' ? 'Signing in…' : 'Sign in with your Google account.'}
              </div>
            </div>
          ) : (
            <>
              <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <div ref={focus === 'email' ? targetRef : undefined}>
                  <label className="atlas-label" htmlFor="login-email">Email</label>
                  <input
                    id="login-email"
                    className="atlas-input"
                    type="email"
                    value={email}
                    onChange={e => setEmail(e.target.value)}
                    placeholder={DEV_EMAIL}
                    autoComplete="email"
                    {...track('email')}
                  />
                </div>
                <div ref={focus === 'password' ? targetRef : undefined}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                    <label className="atlas-label" htmlFor="login-password">Password</label>
                    <button
                      type="button"
                      onClick={() => setShowPassword(v => !v)}
                      aria-pressed={showPassword}
                      style={{ all: 'unset', cursor: 'pointer', fontSize: 13, fontFamily: 'var(--font-display)', color: showPassword ? colors.text : colors.textMuted }}
                    >
                      {showPassword ? 'Hide' : 'Show'}
                    </button>
                  </div>
                  <input
                    id="login-password"
                    className="atlas-input"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={e => setPassword(e.target.value)}
                    placeholder="••••••••"
                    autoComplete="current-password"
                    {...track('password')}
                  />
                  <div style={{ marginTop: 6, fontSize: 12, color: colors.textMuted }}>Development sign-in: any email, password not checked.</div>
                </div>
                <button className="btn-primary" type="submit" style={{ marginTop: 4, width: '100%' }} disabled={phase === 'checking' || phase === 'done'}>
                  {phase === 'checking' ? 'Signing in…' : 'Continue'}
                </button>
              </form>
              <button
                className="btn-ghost"
                style={{ width: '100%', marginTop: 12 }}
                onClick={() => {
                  toast('Google sign-in is off in development; signing in as the dev user');
                  finish(DEV_EMAIL);
                }}
              >
                Continue as the dev user
              </button>
            </>
          )}

          <div style={{ marginTop: 24, paddingTop: 14, borderTop: `1.5px dashed ${colors.border}`, display: 'flex', justifyContent: 'center', gap: 18, fontSize: 13 }}>
            <a className="atlas-link" href={`#${paths.about}`}>What is ATLAS?</a>
            <a className="atlas-link" href="/privacy.html">Privacy</a>
          </div>
        </div>
      </div>
    </div>
  );
}

// reserveLines keeps room for that many lines, with the bubble sitting at the bottom, so a longer or shorter line
// doesn't push the mascot below it up or down.
export function SpeechBubble({ text, align = 'center', reserveLines }: { text: string; align?: 'center' | 'left'; reserveLines?: number }) {
  const bubble = (
    <div
      aria-live="polite"
      style={{
        position: 'relative', alignSelf: align === 'center' ? 'center' : 'flex-start',
        maxWidth: 280, padding: '10px 16px', background: 'var(--atlas-surface)', color: 'var(--atlas-text)',
        border: '2px solid var(--atlas-text)', borderRadius: '18px 22px 20px 16px / 16px 20px 22px 18px',
        fontFamily: 'var(--font-hand)', fontSize: 22, lineHeight: 1.1, textAlign: 'center', boxShadow: 'var(--sketch-shadow)',
      }}
    >
      <span key={text} className="animate-fade-in" style={{ display: 'inline-block' }}>{text}</span>
      <svg width="26" height="18" viewBox="0 0 26 18" style={{ position: 'absolute', bottom: -16, left: align === 'center' ? 'calc(50% - 4px)' : 36 }} aria-hidden>
        <path d="M2 0 L10 16 L18 0" fill="var(--atlas-surface)" stroke="var(--atlas-text)" strokeWidth="2" strokeLinejoin="round" />
        <path d="M3 -1 L18 -1" stroke="var(--atlas-surface)" strokeWidth="3" />
      </svg>
    </div>
  );
  if (!reserveLines) return bubble;
  // line height 22px x 1.1, plus padding and border
  return (
    <div style={{ height: reserveLines * 24.2 + 28, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', alignItems: align === 'center' ? 'center' : 'flex-start', alignSelf: 'stretch' }}>
      {bubble}
    </div>
  );
}
