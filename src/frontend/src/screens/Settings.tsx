// Settings: appearance and accessibility (local, from the design) plus the platform: coordinator connection,
// development role, the admin kill switch (PUT /api/v1/admin/kill-switch, stops every active campaign) and the
// running-endpoint allowlist (/api/v1/admin/endpoints; the harness keeps and enforces it).
import { useState, type ReactNode } from 'react';
import { useTheme, THEMES, type ThemeName } from '../context/ThemeContext';
import { useSession } from '../context/SessionContext';
import { useApiStatus } from '../context/ApiStatusContext';
import { useToast } from '../context/ToastContext';
import { Atlas } from '../components/Atlas';
import { Modal } from '../components/ui';
import { usePoll } from '../api/hooks';
import { platformApi } from '../api/campaigns';
import { ApiError } from '../api/client';
import type { AllowlistEntry } from '../api/types';
import { endpointOrigin } from '../lib/endpoints';

const THEME_ORDER: ThemeName[] = ['notebook', 'blueprint', 'chalkboard', 'ink'];

function ThemeSwatch({ name, active, onSelect }: { name: ThemeName; active: boolean; onSelect: () => void }) {
  const { colors } = useTheme();
  const t = THEMES[name];
  const c = t.colors;

  return (
    <button
      onClick={onSelect}
      style={{
        all: 'unset',
        cursor: 'pointer',
        display: 'flex',
        flexDirection: 'column',
        gap: 0,
        borderRadius: 'var(--sketch-radius)',
        overflow: 'hidden',
        border: active
          ? `2px solid ${colors.text}`
          : `1.5px solid ${colors.border}`,
        transition: 'border-color 0.15s, box-shadow 0.15s, transform 0.15s',
        boxShadow: active ? 'var(--ink-shadow)' : 'none',
        transform: active ? 'rotate(-0.5deg)' : 'none',
        flex: 1,
      }}
    >
      {/* Mini preview canvas */}
      <div style={{ background: c.bg, backgroundImage: `repeating-linear-gradient(180deg, transparent 0 9px, ${c.rule} 9px 10px)`, padding: '16px 14px 12px', display: 'flex', flexDirection: 'column', gap: 8 }}>
        {/* Mini sidebar + main layout */}
        <div style={{ display: 'flex', gap: 6, height: 60 }}>
          {/* Sidebar */}
          <div style={{
            width: 28, background: c.surface2, borderRadius: 2,
            padding: '6px 4px', display: 'flex', flexDirection: 'column', gap: 3,
          }}>
            {[1, 0.4, 0.4, 0.4].map((o, i) => (
              <div key={i} style={{ height: 2, background: c.text, opacity: o, borderRadius: 1 }} />
            ))}
          </div>
          {/* Main content */}
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 5 }}>
            <div style={{ height: 18, background: c.surface, borderRadius: 2, border: `1px solid ${c.border}` }}>
              <div style={{ height: 2, width: '60%', background: c.text, opacity: 0.6, margin: '8px 6px 0' }} />
            </div>
            <div style={{ display: 'flex', gap: 4, flex: 1 }}>
              {[0.7, 0.5, 0.35].map((o, i) => (
                <div key={i} style={{ flex: 1, background: c.surface, borderRadius: 2, border: `1px solid ${c.border}`, opacity: o + 0.3 }}>
                  <div style={{ height: 2, background: c.text, opacity: 0.5, margin: '6px 4px 2px', borderRadius: 1 }} />
                  <div style={{ height: 6, background: c.ok, opacity: 0.8, margin: '0 4px', borderRadius: 1 }} />
                </div>
              ))}
            </div>
          </div>
        </div>
        {/* Mini globe mark + status bar */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, paddingTop: 4, borderTop: `1px solid ${c.border}` }}>
          <span style={{ width: 12, height: 12, borderRadius: '50%', border: `2px solid ${c.text}`, background: c.highlight, flexShrink: 0 }} />
          <div style={{ flex: 1, height: 2, background: c.text, opacity: 0.2, borderRadius: 1 }} />
          <div style={{ width: 16, height: 6, background: c.ok, opacity: 0.85, borderRadius: 1 }} />
          <div style={{ width: 12, height: 6, background: c.warn, opacity: 0.85, borderRadius: 1 }} />
          <div style={{ width: 10, height: 6, background: c.bad, opacity: 0.85, borderRadius: 1 }} />
        </div>
      </div>

      {/* Label */}
      <div style={{
        background: c.surface,
        padding: '10px 14px',
        borderTop: `1px solid ${c.border}`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
      }}>
        <div>
          <div style={{
            fontFamily: 'var(--font-display)',
            fontSize: 16,
            fontWeight: 700,
            color: c.text,
            marginBottom: 2,
          }}>
            {t.label}
          </div>
          <div style={{ fontSize: 11, color: c.textMuted, lineHeight: 1.4 }}>
            {t.description}
          </div>
        </div>
        {active && (
          <div style={{
            width: 18, height: 18, borderRadius: '50%',
            background: c.text, display: 'flex', alignItems: 'center', justifyContent: 'center',
            flexShrink: 0, marginLeft: 10,
          }}>
            <span style={{ fontSize: 10, color: c.bg, fontWeight: 700 }}>✓</span>
          </div>
        )}
      </div>
    </button>
  );
}

function Toggle({ checked, onChange, label, description }: {
  checked: boolean; onChange: (v: boolean) => void; label: string; description: string;
}) {
  const { colors } = useTheme();
  return (
    <div
      style={{
        display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between',
        gap: 20, padding: '16px 20px',
        borderBottom: `1px solid ${colors.border}`,
        cursor: 'pointer',
      }}
      onClick={() => onChange(!checked)}
    >
      <div>
        <div style={{ fontSize: 14, color: colors.text, marginBottom: 3, fontWeight: 500 }}>{label}</div>
        <div style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>{description}</div>
      </div>
      {/* Toggle pill */}
      <div
        style={{
          width: 40, height: 22, borderRadius: 11, flexShrink: 0, marginTop: 2,
          background: checked ? 'var(--atlas-ok)' : colors.surface2,
          border: `1px solid ${checked ? 'var(--atlas-ok)' : colors.borderStrong}`,
          position: 'relative',
          transition: 'background 0.2s, border-color 0.2s',
        }}
      >
        <div style={{
          position: 'absolute',
          top: 2, left: checked ? 20 : 2,
          width: 16, height: 16, borderRadius: '50%',
          background: checked ? colors.surface : colors.textMuted,
          transition: 'left 0.2s, background 0.2s',
        }} />
      </div>
    </div>
  );
}

function SectionHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  const { colors } = useTheme();
  return (
    <div style={{ marginBottom: 16 }}>
      <h2 style={{
        fontFamily: 'var(--font-display)',
        fontSize: 13, fontWeight: 600,
        letterSpacing: '0.02em',
        color: colors.textMuted, margin: 0,
      }}>
        {title}
      </h2>
      {subtitle && (
        <p style={{ fontSize: 12, color: colors.textMuted, margin: '4px 0 0', opacity: 0.7 }}>{subtitle}</p>
      )}
    </div>
  );
}

function PlatformSection() {
  const { colors } = useTheme();
  const { mode, session, setRole } = useSession();
  const { online, ready } = useApiStatus();
  const toast = useToast();
  const isAdmin = session?.role === 'admin';
  const kill = usePoll(() => (isAdmin ? platformApi.getKillSwitch() : Promise.resolve(null)), isAdmin ? 5000 : null, [isAdmin]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const enabled = kill.data?.launches_enabled ?? true;

  const flip = async (launchesEnabled: boolean) => {
    setBusy(true);
    try {
      const res = await platformApi.setKillSwitch(launchesEnabled, launchesEnabled ? undefined : 'admin kill switch (frontend)');
      toast(launchesEnabled ? 'Launches enabled' : `Kill switch on: ${res.stopped_campaigns ?? 0} campaign(s) stopping`, launchesEnabled ? 'var(--atlas-ok)' : 'var(--atlas-bad)');
      setConfirm(false);
      await kill.refresh();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Kill switch failed', 'var(--atlas-bad)');
    } finally {
      setBusy(false);
    }
  };

  const rows: [string, string, string?][] = [
    ['Coordinator', online === null ? 'checking…' : online ? 'reachable' : 'offline', online ? 'var(--atlas-ok)' : online === false ? 'var(--atlas-bad)' : undefined],
    ['Workflow runner', ready ? (ready.workflow ? 'on' : 'off') : '—'],
    ['Stubbed services', ready ? ready.stubbed_services.join(', ') || 'none (real HTTP)' : '—', ready?.stubbed_services.length ? 'var(--atlas-warn)' : undefined],
    ['Sign-in', mode === 'google' ? 'Google' : 'development (X-Dev headers)'],
    ['Signed in as', `${session?.user?.id ?? session?.userId ?? 'dev-user'} · ${session?.email ?? ''}${isAdmin ? ' · admin' : ''}`],
  ];

  return (
    <section style={{ marginBottom: 44 }}>
      <SectionHeader title="Platform" subtitle="Live from coordinator-service" />
      <div className="atlas-card" style={{ padding: '6px 20px', marginBottom: 14 }}>
        {rows.map(([k, v, c], i) => (
          <div key={k} style={{ display: 'flex', justifyContent: 'space-between', padding: '9px 0', borderBottom: i < rows.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
            <span style={{ fontSize: 12, color: colors.textMuted }}>{k}</span>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: c ?? colors.text }}>{v}</span>
          </div>
        ))}
      </div>
      <div className="atlas-card" style={{ overflow: 'hidden' }}>
        {mode === 'dev' && (
          <Toggle
            checked={isAdmin}
            onChange={v => setRole(v ? 'admin' : 'user')}
            label="Act as admin (development)"
            description="Sends X-Dev-Role: admin so the admin endpoints work. With Google sign-in, the role comes from the coordinator."
          />
        )}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 20, padding: '16px 20px' }}>
          <div>
            <div style={{ fontSize: 14, color: colors.text, marginBottom: 3, fontWeight: 500 }}>Global kill switch</div>
            <div style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>
              {isAdmin
                ? enabled
                  ? 'Launches are enabled. Turning the kill switch on stops every active campaign and blocks new ones.'
                  : 'Kill switch is ON: new campaigns and approvals are refused.'
                : mode === 'dev'
                  ? 'Admin only. Turn on "Act as admin" to use it.'
                  : 'Admin only.'}
            </div>
          </div>
          <button
            className={enabled ? 'btn-danger' : 'btn-ghost'}
            disabled={!isAdmin || busy}
            onClick={() => (enabled ? setConfirm(true) : flip(true))}
            style={{ flexShrink: 0, padding: '9px 20px' }}
          >
            {enabled ? '■ Stop Everything' : 'Re-enable Launches'}
          </button>
        </div>
      </div>
      {confirm && (
        <Modal onClose={() => setConfirm(false)} width={420} tone="danger">
          <div style={{ textAlign: 'center' }}>
            <Atlas status="failure" size="md" />
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: 20, letterSpacing: '0.02em', color: colors.text, margin: '16px 0 8px' }}>Stop every campaign?</h2>
            <p style={{ fontSize: 14, color: colors.textMuted, marginBottom: 24, lineHeight: 1.6 }}>All active campaigns are cancelled and cleaned up, and new launches are refused until you re-enable them.</p>
            <div style={{ display: 'flex', gap: 12, justifyContent: 'center' }}>
              <button className="btn-ghost" onClick={() => setConfirm(false)}>Cancel</button>
              <button className="btn-danger" disabled={busy} onClick={() => flip(false)}>{busy ? 'Stopping…' : 'Stop Everything'}</button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}

const MONO = 'var(--font-mono)';

function AllowedEndpointsSection() {
  const { colors } = useTheme();
  const { mode, session } = useSession();
  const toast = useToast();
  const isAdmin = session?.role === 'admin';
  const list = usePoll(() => (isAdmin ? platformApi.endpointAllowlist() : Promise.resolve(null)), isAdmin ? 15000 : null, [isAdmin]);
  const [url, setUrl] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<AllowlistEntry | null>(null);
  const origin = endpointOrigin(url);
  const editable = list.data?.editable ?? false;

  const add = async () => {
    if (!origin) return;
    setBusy(true);
    try {
      const entry = await platformApi.allowEndpoint(origin, note.trim());
      toast(`${entry.origin} is allowed`, 'var(--atlas-ok)');
      setUrl('');
      setNote('');
      await list.refresh();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Could not add the endpoint', 'var(--atlas-bad)');
    } finally {
      setBusy(false);
    }
  };

  const remove = async (entry: AllowlistEntry) => {
    setBusy(true);
    try {
      await platformApi.removeEndpoint(entry.origin);
      toast(`${entry.origin} removed`, 'var(--atlas-warn)');
      setRemoving(null);
      await list.refresh();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'Could not remove the endpoint', 'var(--atlas-bad)');
    } finally {
      setBusy(false);
    }
  };

  const items = list.data?.items ?? [];
  return (
    <section style={{ marginBottom: 44 }}>
      <SectionHeader title="Allowed endpoints" subtitle="Running services the Running Endpoint source may send load to" />
      {!isAdmin ? (
        <div className="atlas-card" style={{ padding: '16px 20px', fontSize: 12, color: colors.textMuted }}>
          {mode === 'dev' ? 'Admin only. Turn on "Act as admin" to see and change the list.' : 'Admin only.'}
        </div>
      ) : (
        <div className="atlas-card" style={{ overflow: 'hidden' }}>
          {list.error && !list.data && (
            <div role="alert" style={{ padding: '14px 20px', fontSize: 12, color: 'var(--atlas-bad)' }}>Could not load the allowlist.</div>
          )}
          {list.data && items.length === 0 && (
            <div style={{ padding: '14px 20px', fontSize: 12, color: colors.textMuted }}>No endpoints are allowed yet.</div>
          )}
          {items.map(entry => (
            <div key={entry.origin} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, padding: '12px 20px', borderBottom: `1px solid ${colors.border}` }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontFamily: MONO, fontSize: 13, color: colors.text, overflowWrap: 'anywhere' }}>{entry.origin}</div>
                <div style={{ fontSize: 11, color: colors.textMuted, marginTop: 3 }}>
                  {entry.source === 'config'
                    ? 'Set in the deployment configuration (ATLAS_ALLOWED_ENDPOINTS)'
                    : `Added by ${entry.added_by ?? 'an administrator'}${entry.added_at ? ` · ${new Date(entry.added_at).toLocaleDateString()}` : ''}`}
                  {entry.note ? ` · ${entry.note}` : ''}
                </div>
              </div>
              {entry.source === 'admin' && editable && (
                <button className="btn-ghost" disabled={busy} onClick={() => setRemoving(entry)} style={{ flexShrink: 0, padding: '6px 14px' }}>
                  Remove
                </button>
              )}
            </div>
          ))}
          {list.data && !editable && (
            <div style={{ padding: '14px 20px', fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>
              On this deployment the list is managed in its configuration (<span style={{ fontFamily: MONO }}>ATLAS_ALLOWED_ENDPOINTS</span> on the harness), because sign-in does not yet verify who an administrator is.
            </div>
          )}
          {list.data && editable && (
            <div style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <input className="atlas-input" aria-label="Endpoint URL" value={url} onChange={e => setUrl(e.target.value)}
                  placeholder="https://staging.example.com" style={{ flex: '2 1 240px', fontFamily: MONO }} />
                <input className="atlas-input" aria-label="Note" value={note} maxLength={200} onChange={e => setNote(e.target.value)}
                  placeholder="Note (whose service it is)" style={{ flex: '1 1 160px' }} />
                <button className="btn-primary" disabled={busy || !origin} onClick={add} style={{ flexShrink: 0 }}>
                  {busy ? 'Saving…' : 'Allow endpoint'}
                </button>
              </div>
              {url.trim() && !origin && (
                <p role="alert" style={{ margin: 0, fontSize: 12, color: 'var(--atlas-warn)' }}>
                  Enter an origin: scheme, host and port, such as https://staging.example.com or http://shop:8080, without a path.
                </p>
              )}
              <p style={{ margin: 0, fontSize: 12, color: colors.textMuted, lineHeight: 1.5 }}>
                Only add services you or your team run: ATLAS sends load to anything on this list. Removing an endpoint stops new runs against it.
              </p>
            </div>
          )}
        </div>
      )}
      {removing && (
        <Modal onClose={() => setRemoving(null)} width={440}>
          <div style={{ textAlign: 'center' }}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: 18, letterSpacing: '0.02em', color: colors.text, margin: '4px 0 8px' }}>Remove endpoint?</h2>
            <p style={{ fontSize: 14, color: colors.textMuted, marginBottom: 24, lineHeight: 1.6 }}>
              <span style={{ fontFamily: MONO, color: colors.text }}>{removing.origin}</span> can no longer be tested, and runs not yet started against it are refused.
            </p>
            <div style={{ display: 'flex', gap: 12, justifyContent: 'center' }}>
              <button className="btn-ghost" onClick={() => setRemoving(null)}>Cancel</button>
              <button className="btn-danger" disabled={busy} onClick={() => remove(removing)}>{busy ? 'Removing…' : 'Remove'}</button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}

export function Settings() {
  const { theme, setTheme, colors, a11y, setA11y } = useTheme();

  return (
    <div style={{
      padding: 'var(--page-y) var(--page-x)',
      maxWidth: 820,
      fontSize: `calc(14px * var(--atlas-text-scale))`,
    }}>
      {/* Header */}
      <div style={{ marginBottom: 40 }}>
        <h1 style={{
          fontFamily: 'var(--font-display)',
          fontSize: 28, fontWeight: 600,
          letterSpacing: '0.02em',
          color: colors.text, margin: 0,
        }}>
          Settings
        </h1>
        <p style={{ fontSize: 13, color: colors.textMuted, marginTop: 6, marginBottom: 0 }}>
          Appearance, accessibility and platform controls
        </p>
      </div>

      {/* ── Appearance ─────────────────────────────────────────────────────── */}
      <section style={{ marginBottom: 44 }}>
        <SectionHeader
          title="Appearance"
          subtitle="Changes apply immediately and are saved locally"
        />

        {/* Theme grid */}
        <div style={{ display: 'flex', gap: 14, marginBottom: 20 }}>
          {THEME_ORDER.map(name => (
            <ThemeSwatch
              key={name}
              name={name}
              active={theme === name}
              onSelect={() => setTheme(name)}
            />
          ))}
        </div>

        {/* Color swatch strip for current theme */}
        <div className="atlas-card" style={{ padding: '14px 18px', display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <span style={{ fontSize: 14, letterSpacing: '0.02em', color: colors.textMuted, fontFamily: 'var(--font-display)', whiteSpace: 'nowrap' }}>
            Current palette
          </span>
          <div style={{ display: 'flex', gap: 6, flex: 1, flexWrap: 'wrap' }}>
            {[
              { color: colors.bg, label: 'Bg' },
              { color: colors.surface, label: 'Surface' },
              { color: colors.text, label: 'Text' },
              { color: colors.textMuted, label: 'Muted' },
              { color: 'var(--atlas-ok)', label: 'Pass' },
              { color: 'var(--atlas-warn)', label: 'Warn' },
              { color: 'var(--atlas-bad)', label: 'Fail' },
            ].map(({ color, label }) => (
              <div key={label} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
                <div style={{
                  width: 28, height: 28, borderRadius: 3,
                  background: color,
                  border: `1px solid ${colors.borderStrong}`,
                }} />
                <span style={{ fontSize: 9, color: colors.textMuted, letterSpacing: '0.06em' }}>{label}</span>
              </div>
            ))}
          </div>
          <span style={{
            fontFamily: 'var(--font-display)', fontSize: 13, fontWeight: 600,
            letterSpacing: '0.02em',
            color: colors.text,
          }}>
            {THEMES[theme].label}
          </span>
        </div>
      </section>

      {/* ── Accessibility ──────────────────────────────────────────────────── */}
      <section style={{ marginBottom: 44 }}>
        <SectionHeader
          title="Accessibility"
          subtitle="These settings affect the entire interface"
        />
        <div className="atlas-card" style={{ overflow: 'hidden' }}>
          <Toggle
            checked={a11y.reduceMotion}
            onChange={v => setA11y({ reduceMotion: v })}
            label="Reduce motion"
            description="Stops the mascot's animations, chart animations and all CSS transitions. Improves usability for motion-sensitive users."
          />
          <Toggle
            checked={a11y.largeText}
            onChange={v => setA11y({ largeText: v })}
            label="Larger text"
            description="Scales all text by 15%. Headings, labels, metrics and body copy all increase proportionally."
          />
          <Toggle
            checked={a11y.enhancedBorders}
            onChange={v => {
              setA11y({ enhancedBorders: v });
              if (v) document.documentElement.classList.add('enhanced-borders');
              else document.documentElement.classList.remove('enhanced-borders');
            }}
            label="Enhanced borders"
            description="Increases border thickness on cards, inputs, and buttons to 2px for higher visual separation."
          />
          <div style={{ padding: '14px 20px' }}>
            <div style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.6 }}>
              <span style={{ color: colors.text, fontWeight: 500 }}>Color usage note: </span>
              ATLAS always pairs status colors (green / amber / red) with both the ATLAS globe mark and a text label (PASS / WARN / FAIL). No information is conveyed by color alone.
            </div>
          </div>
        </div>
      </section>

      <PlatformSection />

      <AllowedEndpointsSection />

      {/* ── Status color preview ───────────────────────────────────────────── */}
      <section style={{ marginBottom: 44 }}>
        <SectionHeader title="Status Color Preview" />
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
          {([
            { status: 'healthy', color: 'var(--atlas-ok)', label: 'PASS', desc: 'Within target, comfortable headroom' },
            { status: 'warning', color: 'var(--atlas-warn)', label: 'WARN', desc: 'Within target but <20% headroom' },
            { status: 'failure', color: 'var(--atlas-bad)', label: 'FAIL', desc: 'SLO violated or test errored' },
          ] as const).map(({ status, color, label, desc }) => (
            <div key={status} className="atlas-card" style={{ padding: '16px 18px', borderColor: `color-mix(in srgb, ${color} 45%, transparent)` }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                <Atlas status={status} size="sm" />
                <span style={{
                  fontFamily: 'var(--font-mono)', fontSize: 12,
                  color, letterSpacing: '0.1em', fontWeight: 600,
                }}>
                  {label}
                </span>
              </div>
              <p style={{ fontSize: 12, color: colors.textMuted, margin: 0, lineHeight: 1.5 }}>{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* ── About ─────────────────────────────────────────────────────────── */}
      <section>
        <SectionHeader title="About" />
        <div className="atlas-card" style={{ padding: '18px 20px' }}>
          {([
            ['Product', 'ATLAS Performance Platform'],
            ['Frontend', `v${__APP_VERSION__} (React)`],
            ['Course', 'AC215 · Team SAYJJ'],
            ['Runs on', 'local Docker Compose (MS2)'],
            // public/privacy.html: what ATLAS stores about people who sign in
            ['Privacy', (
              <a href="/privacy.html" target="_blank" rel="noopener" style={{ color: colors.text, textUnderlineOffset: 3 }}>
                What ATLAS stores about you ↗
              </a>
            )],
          ] as [string, ReactNode][]).map(([k, v], i, arr) => (
            <div key={k} style={{
              display: 'flex', justifyContent: 'space-between', alignItems: 'center',
              padding: '9px 0',
              borderBottom: i < arr.length - 1 ? `1px solid ${colors.border}` : 'none',
            }}>
              <span style={{ fontSize: 12, color: colors.textMuted }}>{k}</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: colors.text }}>{v}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
