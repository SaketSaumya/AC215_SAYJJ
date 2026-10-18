// Secrets & Settings. Secrets, external endpoints and team members are MOCK (no backend yet; secrets must never be
// typed into this demo). The audit log is real: built from campaign events (created, approved, stopped, ended).
import { useState } from 'react';
import { useTheme } from '../context/ThemeContext';
import { useWorkspace } from '../context/WorkspaceContext';
import { useSession } from '../context/SessionContext';
import { useToast } from '../context/ToastContext';
import { MockTag, MONO, PageHeader, Table, td } from '../components/ui';
import { usePoll } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { MOCK_EXTERNAL_ENDPOINTS, MOCK_MEMBERS, MOCK_SECRETS } from '../lib/mocks';
import { dateTime, shortId } from '../lib/format';
import { serviceName } from '../lib/campaign';
import { navigate, paths } from '../lib/router';

const TABS = ['Secrets', 'External Endpoints', 'Members', 'Audit Log'];
const AUDITED: Record<string, string> = {
  'campaign.created': 'Request submitted',
  'approval.granted': 'Test run approved',
  'approval.declined': 'Plan declined',
  'stop.requested': 'Kill switch / stop',
  'campaign.finished': 'Campaign finished',
  'campaign.failed': 'Campaign failed',
  'campaign.cancelled': 'Campaign cancelled',
};

function AuditLog() {
  const { colors } = useTheme();
  const { session } = useSession();
  const log = usePoll(
    async () => {
      const campaigns = (await campaignsApi.list()).items;
      const pages = await Promise.all(campaigns.map(async c => ({ c, events: (await campaignsApi.events(c.id)).items })));
      return pages
        .flatMap(({ c, events }) => events.filter(e => e.type in AUDITED).map(e => ({ c, e })))
        .sort((a, b) => b.e.ts.localeCompare(a.e.ts))
        .slice(0, 100);
    },
    10000,
    [],
  );
  const rows = log.data ?? [];
  return (
    <Table columns={['Time', 'User', 'Action', 'Detail']}>
      {rows.length === 0 && (
        <tr><td colSpan={4} style={{ ...td, color: colors.textMuted }}>{log.loading ? 'Loading…' : 'No activity yet.'}</td></tr>
      )}
      {rows.map(({ c, e }, i) => (
        <tr key={`${c.id}-${e.seq}`} style={{ borderBottom: i < rows.length - 1 ? `1px solid ${colors.border}` : 'none', cursor: 'pointer' }} onClick={() => navigate(paths.results(c.id))}>
          <td style={{ ...td, fontFamily: MONO, color: colors.textMuted, whiteSpace: 'nowrap' }}>{dateTime(e.ts)}</td>
          <td style={{ ...td, color: colors.text }}>{session?.email}</td>
          <td style={{ ...td, fontSize: 13, color: e.level === 'warning' ? '#F2A93B' : colors.text }}>{AUDITED[e.type]}</td>
          <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>
            {serviceName(c.target)} · {shortId(c.id)} · {e.message}
          </td>
        </tr>
      ))}
    </Table>
  );
}

export function Secrets() {
  const { colors } = useTheme();
  const { current } = useWorkspace();
  const { session } = useSession();
  const toast = useToast();
  const [activeTab, setActiveTab] = useState('Secrets');
  const [revealed, setRevealed] = useState<Set<string>>(new Set());
  const mockAction = () => toast('Secret storage is not built yet (demo data)', '#F2A93B');

  return (
    <div style={{ padding: '40px 48px', maxWidth: 1100 }}>
      <PageHeader title="Secrets & Settings" subtitle={<>Workspace: {current.name} <MockTag /></>} />

      <div style={{ display: 'flex', borderBottom: `1px solid ${colors.border}`, marginBottom: 28 }}>
        {TABS.map(tab => (
          <button key={tab} className={`tab-btn ${activeTab === tab ? 'active' : ''}`} onClick={() => setActiveTab(tab)}>{tab}</button>
        ))}
      </div>

      {activeTab === 'Secrets' && (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, gap: 16 }}>
            <p style={{ fontSize: 13, color: colors.textMuted, margin: 0, lineHeight: 1.6 }}>
              Secrets will be encrypted at rest and injected into sandboxes at test time. Today keys live in <span style={{ fontFamily: MONO }}>../secrets</span> or the shell, never in the repo. <MockTag label="demo data" />
            </p>
            <button className="btn-ghost" style={{ fontSize: 12, padding: '7px 16px', flexShrink: 0 }} onClick={mockAction}>+ Add Secret</button>
          </div>
          <Table columns={['Key', 'Value', 'Used By', 'Updated', '']}>
            {MOCK_SECRETS.map((s, i) => (
              <tr key={s.key} style={{ borderBottom: i < MOCK_SECRETS.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
                <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.text }}>{s.key}</td>
                <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.textMuted }}>{revealed.has(s.key) ? s.sample : '••••••••'}</td>
                <td style={{ ...td, color: colors.textMuted }}>{s.usedBy.join(', ')}</td>
                <td style={{ ...td, color: colors.textMuted }}>{s.updated}</td>
                <td style={td}>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      style={{ background: 'none', border: 'none', color: colors.textMuted, fontSize: 11, cursor: 'pointer', fontFamily: 'Playfair Display, serif', letterSpacing: '0.06em' }}
                      onClick={() => setRevealed(prev => { const n = new Set(prev); if (n.has(s.key)) n.delete(s.key); else n.add(s.key); return n; })}
                    >
                      {revealed.has(s.key) ? 'Hide' : 'Reveal'}
                    </button>
                    <button onClick={mockAction} style={{ background: 'none', border: 'none', color: colors.textMuted, fontSize: 11, cursor: 'pointer', fontFamily: 'Playfair Display, serif', letterSpacing: '0.06em' }}>Edit</button>
                    <button onClick={mockAction} style={{ background: 'none', border: 'none', color: '#E0303F', fontSize: 11, cursor: 'pointer', fontFamily: 'Playfair Display, serif', letterSpacing: '0.06em' }}>Delete</button>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        </>
      )}

      {activeTab === 'External Endpoints' && (
        <div className="atlas-card" style={{ padding: '20px 22px' }}>
          <p style={{ fontSize: 13, color: colors.textMuted, marginTop: 0, marginBottom: 20, lineHeight: 1.6 }}>
            External endpoints require ownership verification before ATLAS may send load to them. The Request Validator's authorization check is a placeholder today. <MockTag label="demo data" />
          </p>
          <Table columns={['Endpoint', 'Status', '']}>
            {MOCK_EXTERNAL_ENDPOINTS.map((ep, i) => (
              <tr key={ep.url} style={{ borderBottom: i < MOCK_EXTERNAL_ENDPOINTS.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
                <td style={{ ...td, fontFamily: MONO, fontSize: 13, color: colors.text }}>{ep.url}</td>
                <td style={td}>
                  <span style={{ fontSize: 11, fontFamily: MONO, letterSpacing: '0.08em', color: ep.verified ? '#2FD37A' : '#F2A93B', background: ep.verified ? 'rgba(47,211,122,0.1)' : 'rgba(242,169,59,0.1)', padding: '3px 10px', borderRadius: 2 }}>
                    {ep.verified ? '✓ Verified' : '⚠ Pending verification'}
                  </span>
                </td>
                <td style={{ ...td, textAlign: 'right' }}>
                  {!ep.verified && <button className="btn-ghost" style={{ fontSize: 11, padding: '5px 14px' }} onClick={mockAction}>Verify ownership</button>}
                </td>
              </tr>
            ))}
          </Table>
        </div>
      )}

      {activeTab === 'Members' && (
        <Table columns={['Name', 'Email', 'Role', 'Joined', '']}>
          {[{ name: 'You', email: session?.email ?? '', role: session?.role === 'admin' ? 'Admin' : 'Owner', joined: 'signed in', you: true }, ...MOCK_MEMBERS.map(m => ({ ...m, you: false }))].map((m, i) => (
            <tr key={m.email} style={{ borderBottom: i < MOCK_MEMBERS.length ? `1px solid ${colors.border}` : 'none' }}>
              <td style={{ ...td, fontSize: 13, color: colors.text }}>{m.name} {!m.you && <MockTag />}</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{m.email}</td>
              <td style={td}>
                <span style={{ fontSize: 11, fontFamily: 'Playfair Display, serif', letterSpacing: '0.08em', textTransform: 'uppercase', color: m.you ? colors.text : colors.textMuted, background: colors.border, padding: '2px 10px', borderRadius: 2 }}>{m.role}</span>
              </td>
              <td style={{ ...td, color: colors.textMuted }}>{m.joined}</td>
              <td style={{ ...td, textAlign: 'right' }}>
                {!m.you && <button onClick={mockAction} style={{ background: 'none', border: 'none', color: colors.textMuted, fontSize: 11, cursor: 'pointer', fontFamily: 'Playfair Display, serif' }}>Remove</button>}
              </td>
            </tr>
          ))}
        </Table>
      )}

      {activeTab === 'Audit Log' && <AuditLog />}
    </div>
  );
}
