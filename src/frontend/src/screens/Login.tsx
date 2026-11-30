import { useState, useRef, useCallback } from 'react';
import { ApiError } from '../api/client';
import { GoogleSignInButton } from '../components/GoogleSignInButton';
import { Skull } from '../components/Skull';
import { useTheme, THEMES, type ThemeName } from '../context/ThemeContext';
import { DEV_EMAIL, useSession } from '../context/SessionContext';
import { useToast } from '../context/ToastContext';

// Sign-in, as the coordinator expects it (GET /auth/config):
// - google: the "Sign in with Google" button; the coordinator checks the ID token and starts a session cookie.
// - dev: development sign-in. The email becomes the coordinator's X-Dev-User; the password is not checked.
//   dev@atlas.local is the coordinator's seeded user.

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

export function Login({ onLogin }: { onLogin: () => void }) {
  const { mode, googleClientId, ended, signIn, signInWithGoogle } = useSession();
  const [googleError, setGoogleError] = useState<string | null>(null);
  const toast = useToast();
  const { colors, theme, setTheme, a11y, setA11y } = useTheme();
  const [email, setEmail] = useState(DEV_EMAIL);
  const [password, setPassword] = useState('');
  const [skullStatus, setSkullStatus] = useState<'idle' | 'healthy'>('idle');
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [eyeOffset, setEyeOffset] = useState({ x: 0, y: 0 });
  const [eyeIntensity, setEyeIntensity] = useState(0);
  const [a11yOpen, setA11yOpen] = useState(false);
  const skullRef = useRef<HTMLDivElement>(null);

  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    if (!skullRef.current) return;
    const rect = skullRef.current.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const dx = e.clientX - cx;
    const dy = e.clientY - cy;
    const dist = Math.sqrt(dx * dx + dy * dy);

    const maxDist = Math.max(window.innerWidth, window.innerHeight) * 0.5;
    const trackFactor = Math.min(dist / maxDist, 1);
    const angle = Math.atan2(dy, dx);
    setEyeOffset({
      x: Math.cos(angle) * 5 * trackFactor,
      y: Math.sin(angle) * 5 * trackFactor,
    });

    const intensity = Math.max(0, 1 - dist / 500);
    setEyeIntensity(intensity * intensity);
  }, []);

  const finish = async (address: string) => {
    setLoading(true);
    const { online } = await signIn(address);
    setSkullStatus('healthy');
    if (!online) toast('Signed in offline: the coordinator is not reachable', '#F2A93B');
    setTimeout(() => onLogin(), 700);
  };

  const finishGoogle = async (credential: string) => {
    setLoading(true);
    setGoogleError(null);
    try {
      await signInWithGoogle(credential);
    } catch (e) {
      setGoogleError(signInError(e));
      setLoading(false);
      return false;
    }
    setSkullStatus('healthy');
    setTimeout(() => onLogin(), 700);
    return true;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!loading) finish(email);
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: colors.bg, flexDirection: 'column',
        transition: 'background 0.25s ease',
      }}
      onMouseMove={handleMouseMove}
    >
      {/* Top / bottom rules */}
      <div style={{ position: 'fixed', top: 0, left: 0, right: 0, height: 1, background: colors.border }} />
      <div style={{ position: 'fixed', bottom: 0, left: 0, right: 0, height: 1, background: colors.border }} />

      {/* Accessibility panel — bottom-right corner */}
      <div style={{ position: 'fixed', bottom: 20, right: 24, zIndex: 200 }}>
        {a11yOpen && (
          <div style={{
            position: 'absolute', bottom: 'calc(100% + 10px)', right: 0,
            width: 260,
            background: colors.surface,
            border: `1px solid ${colors.borderStrong}`,
            borderRadius: 6,
            boxShadow: '0 8px 32px rgba(0,0,0,0.45)',
            animation: 'fade-in 0.15s ease-out',
            overflow: 'hidden',
          }}>
            {/* Theme swatches */}
            <div style={{ padding: '14px 16px 10px', borderBottom: `1px solid ${colors.border}` }}>
              <div style={{ fontSize: 10, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif', marginBottom: 10 }}>
                Appearance
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                {(Object.entries(THEMES) as [ThemeName, typeof THEMES[ThemeName]][]).map(([key, t]) => (
                  <button
                    key={key}
                    onClick={() => setTheme(key)}
                    style={{
                      all: 'unset', cursor: 'pointer',
                      borderRadius: 4,
                      border: `1px solid ${theme === key ? colors.text : colors.border}`,
                      background: t.colors.bg,
                      padding: '8px 10px',
                      display: 'flex', alignItems: 'center', gap: 7,
                      transition: 'border-color 0.15s',
                    }}
                  >
                    <span style={{
                      width: 10, height: 10, borderRadius: '50%', flexShrink: 0,
                      background: t.colors.text, border: `1px solid ${t.colors.border}`,
                    }} />
                    <span style={{ fontSize: 11, color: t.colors.text, fontFamily: 'Playfair Display, serif', letterSpacing: '0.04em' }}>
                      {t.label}
                    </span>
                    {theme === key && (
                      <span style={{ marginLeft: 'auto', fontSize: 10, color: t.colors.text }}>✓</span>
                    )}
                  </button>
                ))}
              </div>
            </div>

            {/* Accessibility toggles */}
            <div style={{ padding: '10px 16px 14px' }}>
              <div style={{ fontSize: 10, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif', marginBottom: 10 }}>
                Accessibility
              </div>
              {([
                { key: 'reduceMotion', label: 'Reduce motion' },
                { key: 'largeText',    label: 'Large text' },
                { key: 'enhancedBorders', label: 'Enhanced borders' },
              ] as { key: keyof typeof a11y; label: string }[]).map(item => (
                <div key={item.key} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
                  <span style={{ fontSize: 12, color: colors.text, fontFamily: 'Inter, sans-serif' }}>{item.label}</span>
                  <button
                    onClick={() => setA11y({ [item.key]: !a11y[item.key] })}
                    style={{
                      all: 'unset', cursor: 'pointer',
                      width: 32, height: 18, borderRadius: 9,
                      background: a11y[item.key] ? colors.text : colors.border,
                      position: 'relative', transition: 'background 0.2s',
                      flexShrink: 0,
                    }}
                  >
                    <span style={{
                      position: 'absolute', top: 2,
                      left: a11y[item.key] ? 16 : 2,
                      width: 14, height: 14, borderRadius: '50%',
                      background: a11y[item.key] ? colors.bg : colors.textMuted,
                      transition: 'left 0.2s, background 0.2s',
                    }} />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Trigger button */}
        <button
          onClick={() => setA11yOpen(v => !v)}
          title="Accessibility & appearance"
          style={{
            all: 'unset', cursor: 'pointer',
            width: 32, height: 32, borderRadius: '50%',
            border: `1px solid ${a11yOpen ? colors.borderStrong : colors.border}`,
            background: a11yOpen ? colors.surface : 'transparent',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: colors.textMuted,
            transition: 'border-color 0.15s, background 0.15s',
          }}
        >
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
            <circle cx="7" cy="7" r="6" stroke="currentColor" strokeWidth="1.1" />
            <circle cx="7" cy="4.5" r="1" fill="currentColor" />
            <line x1="7" y1="6.5" x2="7" y2="10.5" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
          </svg>
        </button>
      </div>

      <div
        className="animate-fade-in"
        style={{ width: 400, display: 'flex', flexDirection: 'column', alignItems: 'center' }}
      >
        {/* Logo skull — eyes track cursor, close when password is revealed */}
        <div ref={skullRef} style={{ marginBottom: 24 }}>
          <Skull
            status={skullStatus}
            size="xl"
            pulse={loading}
            eyeOffset={showPassword ? undefined : eyeOffset}
            eyeIntensity={showPassword ? 0 : eyeIntensity}
            eyesClosed={showPassword}
            lineColor={colors.text}
            bgColor={colors.bg}
          />
        </div>

        {/* Wordmark */}
        <h1 style={{
          fontFamily: 'Playfair Display, serif',
          fontSize: 42, fontWeight: 700,
          letterSpacing: '0.35em', color: colors.text,
          margin: 0, textTransform: 'uppercase',
        }}>
          ATLAS
        </h1>

        {/* Tagline */}
        <p style={{
          fontFamily: 'Playfair Display, serif',
          fontSize: 13, color: colors.textMuted,
          letterSpacing: '0.18em',
          marginTop: 8, marginBottom: 40,
          fontStyle: 'italic',
        }}>
          Find the breaking point before your users do.
        </p>

        <div style={{ width: '100%', height: 1, background: colors.border, marginBottom: 32 }} />

        {mode === 'google' ? (
          <div style={{ width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 14 }}>
            {ended && !googleError && (
              <div role="status" style={{ fontSize: 13, color: colors.textMuted, textAlign: 'center' }}>
                Your session ended. Sign in again to continue.
              </div>
            )}
            {googleError && (
              <div role="alert" style={{ fontSize: 13, color: '#E0303F', textAlign: 'center', lineHeight: 1.5 }}>
                {googleError}
              </div>
            )}
            {googleClientId ? (
              <GoogleSignInButton
                clientId={googleClientId}
                dark={theme !== 'bone'}
                width={400}
                onCredential={finishGoogle}
              />
            ) : (
              <div role="alert" style={{ fontSize: 13, color: '#E0303F' }}>Google sign-in is not configured on this deployment.</div>
            )}
            <div style={{ fontSize: 11, color: colors.textMuted, opacity: 0.8, textAlign: 'center' }}>
              {loading ? 'Signing in…' : 'Sign in with your Google account.'}{' '}
              <a href="/privacy.html" style={{ color: colors.textMuted, textUnderlineOffset: 3 }}>Privacy</a>
            </div>
          </div>
        ) : (
          <>
          {/* Form */}
          <form onSubmit={handleSubmit} style={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 14 }}>
            {/* Email */}
            <div>
              <label style={{ display: 'block', fontSize: 11, letterSpacing: '0.12em', color: colors.textMuted, marginBottom: 6, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif' }}>
                Email
              </label>
              <input
                className="atlas-input"
                type="email"
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder={DEV_EMAIL}
                autoComplete="email"
              />
            </div>

            {/* Password */}
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 6 }}>
                <label style={{ fontSize: 11, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif' }}>
                  Password
                </label>
                {/* Reveal toggle — subtle, right-aligned */}
                <button
                  type="button"
                  onClick={() => setShowPassword(v => !v)}
                  style={{
                    all: 'unset', cursor: 'pointer',
                    fontSize: 11, fontFamily: 'Playfair Display, serif',
                    letterSpacing: '0.08em',
                    color: showPassword ? colors.text : colors.textMuted,
                    transition: 'color 0.15s',
                    display: 'flex', alignItems: 'center', gap: 5,
                  }}
                >
                  {/* Small inline eye / closed-eye glyph */}
                  <svg width="14" height="10" viewBox="0 0 14 10" fill="none">
                    {showPassword ? (
                      /* Closed eye — two lines forming an X over an arc */
                      <>
                        <path d="M1 1 Q7 8 13 1" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" fill="none" />
                        <line x1="4" y1="7" x2="2" y2="10" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
                        <line x1="7" y1="8" x2="7" y2="10" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
                        <line x1="10" y1="7" x2="12" y2="10" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
                      </>
                    ) : (
                      /* Open eye — arc + pupil */
                      <>
                        <path d="M1 5 Q7 -1 13 5 Q7 11 1 5Z" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" fill="none" />
                        <circle cx="7" cy="5" r="2" stroke="currentColor" strokeWidth="1.2" fill="none" />
                      </>
                    )}
                  </svg>
                  {showPassword ? 'Hide' : 'Reveal'}
                </button>
              </div>

              <div style={{ position: 'relative' }}>
                <input
                  className="atlas-input"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  style={{ paddingRight: 48 }}
                />
                {/* Lock icon inside the field */}
                <span style={{
                  position: 'absolute', right: 14, top: '50%', transform: 'translateY(-50%)',
                  fontSize: 13, color: colors.textMuted, pointerEvents: 'none',
                  opacity: 0.5,
                }}>
                  {showPassword ? '🔓' : '🔒'}
                </span>
              </div>
              <div style={{ marginTop: 6, fontSize: 11, color: colors.textMuted, opacity: 0.8 }}>
                Development sign-in: any email, password not checked.
              </div>

            </div>

            <button className="btn-primary" type="submit" style={{ marginTop: 6, width: '100%' }}>
              {loading ? 'Authenticating…' : 'Continue'}
            </button>
          </form>

          {/* Divider */}
          <div style={{ width: '100%', display: 'flex', alignItems: 'center', gap: 12, margin: '20px 0' }}>
            <div style={{ flex: 1, height: 1, background: colors.border }} />
            <span style={{ fontSize: 11, color: colors.textMuted, letterSpacing: '0.1em' }}>OR</span>
            <div style={{ flex: 1, height: 1, background: colors.border }} />
          </div>

          {/* Google */}
          <button
            className="btn-ghost"
            style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10 }}
            onClick={() => {
              toast('Google sign-in is off in development; signing in as the dev user', '#B9B2A3');
              finish(DEV_EMAIL);
            }}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
              <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
              <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
              <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05"/>
              <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
            </svg>
            Continue with Google
          </button>

          <p style={{ marginTop: 20, fontSize: 13, color: colors.textMuted }}>
            No account?{' '}
            <a href="#" style={{ color: colors.text, textDecoration: 'underline', textUnderlineOffset: 3 }} onClick={e => { e.preventDefault(); toast('Any email works in development sign-in.', '#B9B2A3'); }}>
              Create one
            </a>
          </p>
          </>
        )}
      </div>
    </div>
  );
}
