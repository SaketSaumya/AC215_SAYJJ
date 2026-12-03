// App shell: a notebook. The sidebar is the cover flap (logo, navigation, running campaigns, account); the
// main area is lined paper. Below 900px wide the sidebar becomes a drawer opened from a top bar (index.css, .app-*).
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Atlas } from './Atlas';
import { Icon, type IconName } from './Icon';
import { useTheme } from '../context/ThemeContext';
import { useSession } from '../context/SessionContext';
import { useApiStatus } from '../context/ApiStatusContext';
import { usePoll } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { navigate, paths } from '../lib/router';
import { serviceName, healthFor, PHASE_TEXT } from '../lib/campaign';

export type NavScreen = 'home' | 'new' | 'history' | 'settings' | 'campaign' | 'about';

const NAV_ITEMS: { id: NavScreen; label: string; icon: IconName; path: string }[] = [
  { id: 'home', label: 'Services', icon: 'services', path: paths.home },
  { id: 'new', label: 'New Test', icon: 'new', path: paths.newTest() },
  { id: 'history', label: 'History', icon: 'history', path: paths.history },
];

export function Layout({ children, active, routeKey, onLogout }: { children: ReactNode; active: NavScreen; routeKey: string; onLogout: () => void }) {
  const { colors } = useTheme();
  const { session } = useSession();
  const { online } = useApiStatus();
  const running = usePoll(() => campaignsApi.list('ACTIVE'), 4000, [session?.userId]);
  const live = (running.data?.items ?? []).filter(c => !['UNDERSTANDING', 'NEEDS_INPUT', 'VALIDATING', 'AWAITING_APPROVAL'].includes(c.phase));
  const mainRef = useRef<HTMLElement>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  // A new page starts at the top of the sheet, with the drawer closed
  useEffect(() => {
    mainRef.current?.scrollTo({ top: 0 });
    setDrawerOpen(false);
  }, [routeKey]);
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setDrawerOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawerOpen]);

  const logo = (compact: boolean) => (
    <>
      <Atlas status={live.length ? 'running' : 'idle'} size="sm" title={live.length ? `${live.length} campaign${live.length > 1 ? 's' : ''} running` : 'ATLAS'} />
      <span style={{ display: 'flex', flexDirection: 'column', lineHeight: 1 }}>
        <span style={{ fontFamily: 'var(--font-display)', fontSize: compact ? 22 : 26, fontWeight: 700, letterSpacing: '0.06em', color: colors.text }}>ATLAS</span>
        {!compact && <span style={{ fontFamily: 'var(--font-hand)', fontSize: 16, color: colors.textMuted, marginTop: 2 }}>carries the load</span>}
      </span>
    </>
  );

  return (
    <div className="app-shell" style={{ background: colors.bg }}>
      <header className="app-topbar" style={{ background: colors.surface2, borderBottom: `2px dashed ${colors.border}` }}>
        <button type="button" className="app-menu-btn" onClick={() => setDrawerOpen(true)} aria-label="Open menu" aria-expanded={drawerOpen} aria-controls="atlas-sidebar">
          <svg width="22" height="22" viewBox="0 0 22 22" fill="none" aria-hidden>
            <path d="M3.5 6 C8 5.6 14 5.7 18.6 6.1 M3.4 11.1 C8 10.8 14 10.9 18.5 11 M3.6 16 C8 15.8 14 16.1 18.4 15.9" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </button>
        <button type="button" onClick={() => navigate(paths.home)} style={{ all: 'unset', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 8 }} aria-label="ATLAS home">
          {logo(true)}
        </button>
      </header>
      {drawerOpen && <div className="app-backdrop" onClick={() => setDrawerOpen(false)} aria-hidden />}

      <aside
        id="atlas-sidebar"
        className={`app-sidebar${drawerOpen ? ' open' : ''}`}
        style={{ background: colors.surface2, borderRight: `2px dashed ${colors.border}` }}
        onClick={e => { if ((e.target as HTMLElement).closest('a')) setDrawerOpen(false); }}
      >
        <button
          type="button"
          onClick={() => navigate(paths.home)}
          style={{ all: 'unset', cursor: 'pointer', padding: '20px 20px 16px', display: 'flex', alignItems: 'center', gap: 10 }}
          aria-label="ATLAS home"
        >
          {logo(false)}
        </button>

        <nav style={{ padding: '8px 12px', display: 'flex', flexDirection: 'column', gap: 2 }} aria-label="Main">
          {NAV_ITEMS.map(item => (
            <a
              key={item.id}
              href={`#${item.path}`}
              className={`nav-item ${active === item.id ? 'active' : ''}`}
              aria-current={active === item.id ? 'page' : undefined}
              style={{ textDecoration: 'none' }}
            >
              <span className="nav-icon"><Icon name={item.icon} /></span>
              <span>{item.label}</span>
            </a>
          ))}
        </nav>

        {live.length > 0 && (
          <div style={{ padding: '10px 12px 0' }}>
            <div style={{ padding: '0 14px 6px', fontSize: 15, color: colors.textMuted, fontFamily: 'var(--font-hand)' }}>
              Running now
            </div>
            {live.map(c => (
              <a key={c.id} href={`#${paths.live(c.id)}`} className="nav-item" title={PHASE_TEXT[c.phase]} style={{ alignItems: 'flex-start', textDecoration: 'none' }}>
                <span style={{ paddingTop: 3 }}>
                  <Atlas status={healthFor(c)} size="xs" />
                </span>
                <span style={{ minWidth: 0 }}>
                  <span style={{ display: 'block', fontFamily: 'var(--font-mono)', fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {serviceName(c.target)}
                  </span>
                  <span style={{ display: 'block', fontSize: 11, fontFamily: 'var(--font-body)', color: colors.textMuted }}>{PHASE_TEXT[c.phase]}</span>
                </span>
              </a>
            ))}
          </div>
        )}

        <div style={{ flex: 1 }} />

        <div style={{ padding: '0 12px 18px' }}>
          <div style={{ height: 0, borderTop: `1.5px dashed ${colors.border}`, marginBottom: 8 }} />
          <a href={`#${paths.about}`} className={`nav-item ${active === 'about' ? 'active' : ''}`} style={{ textDecoration: 'none' }} aria-current={active === 'about' ? 'page' : undefined}>
            <span className="nav-icon"><Icon name="about" /></span>
            <span>About ATLAS</span>
          </a>
          <a href={`#${paths.settings}`} className={`nav-item ${active === 'settings' ? 'active' : ''}`} style={{ textDecoration: 'none' }} aria-current={active === 'settings' ? 'page' : undefined}>
            <span className="nav-icon"><Icon name="settings" /></span>
            <span>Settings</span>
          </a>
          <LogoutButton onLogout={onLogout} />
          <div style={{ padding: '6px 14px 0', fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>
            <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={session?.email}>
              {session?.email}
              {session?.role === 'admin' && <span className="marker" style={{ marginLeft: 6, fontSize: 11, fontWeight: 700 }}>admin</span>}
            </div>
            <div style={{ opacity: 0.75, display: 'flex', alignItems: 'center', gap: 6 }}>
              v{__APP_VERSION__}
              <span
                title={online ? 'Coordinator reachable' : 'Coordinator offline'}
                style={{ width: 7, height: 7, borderRadius: '50%', background: online === null ? colors.textMuted : online ? 'var(--atlas-ok)' : 'var(--atlas-bad)' }}
              />
            </div>
          </div>
        </div>
      </aside>

      <main ref={mainRef} className="atlas-paper app-main">
        {online === false && <OfflineBanner />}
        <div key={routeKey} className="animate-page" style={{ minHeight: '100%' }}>
          {children}
        </div>
      </main>
    </div>
  );
}

function OfflineBanner() {
  return (
    <div
      role="alert"
      style={{
        margin: '16px var(--page-x) 0', padding: '10px 16px', background: 'color-mix(in srgb, var(--atlas-bad) 10%, var(--atlas-surface))',
        border: '1.5px solid var(--atlas-bad)', borderRadius: 'var(--sketch-radius-sm)',
        color: 'var(--atlas-bad)', fontSize: 12, fontFamily: 'var(--font-mono)', lineHeight: 1.6,
      }}
    >
      Coordinator offline. Start it with: <span style={{ color: 'var(--atlas-text)' }}>cd src/coordinator-service && uv run python -m atlas_coordinator</span>
    </div>
  );
}

function LogoutButton({ onLogout }: { onLogout: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const handleClick = () => {
    if (confirming) onLogout();
    else {
      setConfirming(true);
      setTimeout(() => setConfirming(false), 3000);
    }
  };
  return (
    <button type="button" className="nav-item" onClick={handleClick} style={confirming ? { color: 'var(--atlas-bad)' } : undefined}>
      <span className="nav-icon" style={{ transition: 'transform 0.2s', transform: confirming ? 'rotate(180deg)' : 'none' }}><Icon name="signout" /></span>
      <span>{confirming ? 'Click again to sign out' : 'Sign out'}</span>
    </button>
  );
}
