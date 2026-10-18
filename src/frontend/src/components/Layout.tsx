// App shell from the design: sidebar (logo, workspace, nav, running campaigns, account) + main area.
import { useState, type ReactNode } from 'react';
import { Skull } from './Skull';
import { useTheme } from '../context/ThemeContext';
import { useSession } from '../context/SessionContext';
import { useApiStatus } from '../context/ApiStatusContext';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';
import { usePoll } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { navigate, paths } from '../lib/router';
import { serviceName, skullFor, PHASE_TEXT } from '../lib/campaign';

export type NavScreen = 'home' | 'new' | 'history' | 'secrets' | 'settings' | 'campaign';

const NAV_ITEMS: { id: NavScreen; label: string; icon: string; path: string }[] = [
  { id: 'home', label: 'Services', icon: '⬡', path: paths.home },
  { id: 'new', label: 'New Test', icon: '+', path: paths.newTest() },
  { id: 'history', label: 'History', icon: '◷', path: paths.history },
  { id: 'secrets', label: 'Secrets', icon: '⊠', path: paths.secrets },
];

export function Layout({ children, active, onLogout }: { children: ReactNode; active: NavScreen; onLogout: () => void }) {
  const { colors } = useTheme();
  const { session } = useSession();
  const { online } = useApiStatus();
  const running = usePoll(() => campaignsApi.list('ACTIVE'), 4000, [session?.userId]);
  const live = (running.data?.items ?? []).filter(c => !['UNDERSTANDING', 'NEEDS_INPUT', 'VALIDATING', 'AWAITING_APPROVAL'].includes(c.phase));

  return (
    <div style={{ display: 'flex', minHeight: '100vh', background: colors.bg }}>
      <aside
        style={{
          width: 220, minWidth: 220, background: colors.surface2, borderRight: `1px solid ${colors.border}`,
          display: 'flex', flexDirection: 'column', position: 'sticky', top: 0, height: '100vh', overflowY: 'auto',
        }}
      >
        <div
          style={{ padding: '22px 20px 18px', borderBottom: `1px solid ${colors.border}`, display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}
          onClick={() => navigate(paths.home)}
        >
          <Skull status={live.length ? 'running' : 'idle'} size="sm" />
          <span style={{ fontFamily: 'Playfair Display, serif', fontSize: 18, fontWeight: 700, letterSpacing: '0.28em', color: colors.text, textTransform: 'uppercase' }}>
            ATLAS
          </span>
        </div>

        <WorkspaceSwitcher />

        <nav style={{ padding: '8px 12px', display: 'flex', flexDirection: 'column', gap: 2 }}>
          {NAV_ITEMS.map(item => (
            <div key={item.id} className={`nav-item ${active === item.id ? 'active' : ''}`} onClick={() => navigate(item.path)}>
              <span style={{ fontSize: 14, width: 16, textAlign: 'center', fontFamily: 'monospace' }}>{item.icon}</span>
              <span>{item.label}</span>
              {item.id === 'new' && (
                <span
                  style={{
                    marginLeft: 'auto', background: colors.text, color: colors.bg, fontSize: 10, width: 16, height: 16, borderRadius: '50%',
                    display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700,
                  }}
                >
                  +
                </span>
              )}
            </div>
          ))}
        </nav>

        {live.length > 0 && (
          <div style={{ padding: '10px 12px 0' }}>
            <div style={{ padding: '0 16px 6px', fontSize: 10, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif' }}>
              Running
            </div>
            {live.map(c => (
              <div key={c.id} className="nav-item" onClick={() => navigate(paths.live(c.id))} title={PHASE_TEXT[c.phase]} style={{ alignItems: 'flex-start' }}>
                <span style={{ paddingTop: 4 }}>
                  <Skull status={skullFor(c)} size="xs" />
                </span>
                <span style={{ minWidth: 0 }}>
                  <span style={{ display: 'block', fontFamily: 'JetBrains Mono, monospace', fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {serviceName(c.target)}
                  </span>
                  <span style={{ display: 'block', fontSize: 10, color: colors.textMuted }}>{PHASE_TEXT[c.phase]}</span>
                </span>
              </div>
            ))}
          </div>
        )}

        <div style={{ flex: 1 }} />

        <div style={{ padding: '0 12px 20px' }}>
          <div style={{ height: 1, background: colors.border, marginBottom: 8 }} />
          <div className={`nav-item ${active === 'settings' ? 'active' : ''}`} onClick={() => navigate(paths.settings)}>
            <span style={{ fontSize: 13 }}>⚙</span>
            <span>Settings</span>
          </div>
          <LogoutButton onLogout={onLogout} />
          <div style={{ padding: '6px 16px 0', fontSize: 11, color: colors.textMuted, lineHeight: 1.5 }}>
            <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={session?.email}>
              {session?.email}
              {session?.role === 'admin' && <span style={{ color: '#F2A93B' }}> · admin</span>}
            </div>
            <div style={{ opacity: 0.6, display: 'flex', alignItems: 'center', gap: 6 }}>
              v{__APP_VERSION__}
              <span
                title={online ? 'Coordinator reachable' : 'Coordinator offline'}
                style={{ width: 6, height: 6, borderRadius: '50%', background: online === null ? colors.textMuted : online ? '#2FD37A' : '#E0303F' }}
              />
            </div>
          </div>
        </div>
      </aside>

      <main style={{ flex: 1, overflowY: 'auto', minWidth: 0, background: colors.bg }}>
        {online === false && <OfflineBanner />}
        {children}
      </main>
    </div>
  );
}

function OfflineBanner() {
  return (
    <div
      style={{
        padding: '10px 48px', background: 'rgba(224,48,63,0.08)', borderBottom: '1px solid rgba(224,48,63,0.3)',
        color: '#E0303F', fontSize: 12, fontFamily: 'JetBrains Mono, monospace', lineHeight: 1.6,
      }}
    >
      Coordinator offline. Start it with: <span style={{ color: '#F4EFE3' }}>cd src/coordinator-service && uv run python -m atlas_coordinator</span>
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
    <div className="nav-item" onClick={handleClick} style={{ color: confirming ? '#E0303F' : undefined }}>
      <span style={{ fontSize: 13, transition: 'transform 0.2s', transform: confirming ? 'rotate(180deg)' : 'none', display: 'inline-block' }}>⎋</span>
      <span style={{ fontSize: 13 }}>{confirming ? 'Confirm sign out' : 'Sign out'}</span>
    </div>
  );
}
