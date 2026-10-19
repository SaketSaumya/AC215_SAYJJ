// History: every campaign as a "run", with capacity and p95-at-capacity trends, filters and a two-run comparison.
// Data: GET /campaigns, then each campaign's detail (estimate, field_sources) and evidence. Commit/branch columns
// from the design need git-based targets, which are out of scope, so they show the image tag instead.
import { useMemo, useState } from 'react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useTheme } from '../context/ThemeContext';
import { Skull, SkullBadge } from '../components/Skull';
import { EmptyState, ErrorNote, MONO, PageHeader, chartAxis, chartTooltip } from '../components/ui';
import { usePoll } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { clarificationApi } from '../api/clarification';
import { userSpecFrom } from '../panels/clarification/plan';
import { analysisApi } from '../api/analysis';
import type { CampaignSummary, Evidence } from '../api/types';
import { campaignRoute, evidenceUsable, errorRateOf, imageTag, p95Of, serviceName, skullFor, sloVerdict, specOf, type SkullStatus } from '../lib/campaign';
import { dateTime, num } from '../lib/format';
import { navigate } from '../lib/router';

type Origin = 'agent' | 'user' | 'mixed';

interface Run {
  n: number;
  c: CampaignSummary;
  capacity: number | null; // point estimate of a finished run (null for lower-bound-only or unfinished runs)
  lowerOnly: number | null; // "at least" value when no failing rate was observed
  p95: number | null;
  errors: number | null;
  delta: number | null;
  status: SkullStatus;
  origin: Origin;
  p95Target: number | null;
}

const DOT: Record<SkullStatus, string> = { healthy: '#2FD37A', warning: '#F2A93B', failure: '#E0303F', running: '#2FD37A', idle: '#B9B2A3' };

function OriginBadge({ origin }: { origin: Origin }) {
  const { colors } = useTheme();
  return (
    <span
      style={{
        fontSize: 9, letterSpacing: '0.08em', fontFamily: 'Playfair Display, serif', textTransform: 'uppercase', padding: '2px 7px', borderRadius: 2,
        border: `1px solid ${origin === 'user' ? colors.text : colors.border}`, background: origin === 'user' ? colors.text : 'transparent',
        color: origin === 'user' ? colors.bg : colors.textMuted,
      }}
    >
      {origin === 'agent' ? 'Agent' : origin === 'user' ? 'User' : 'Mixed'}
    </span>
  );
}

function capAt(evidence: Evidence[]): Evidence | undefined {
  return evidence.filter(e => evidenceUsable(e) && sloVerdict(e) === 'PASS').sort((a, b) => (b.offered_rps ?? 0) - (a.offered_rps ?? 0))[0];
}

export function History() {
  const { colors } = useTheme();
  const [compare, setCompare] = useState<string[]>([]);
  const [statusFilter, setStatusFilter] = useState<'all' | SkullStatus>('all');
  const [targetFilter, setTargetFilter] = useState('all');

  const campaigns = usePoll(() => campaignsApi.list(), 8000, []);
  const items = campaigns.data?.items ?? [];
  const signature = items.map(c => `${c.id}:${c.status}:${c.experiments}`).join(',');
  const enriched = usePoll(
    () =>
      Promise.all(
        items.map(async c => {
          const [detail, evidence, messages] = await Promise.all([
            campaignsApi.get(c.id),
            analysisApi.evidence(c.id).catch(() => [] as Evidence[]),
            clarificationApi.messages(c.id).catch(() => []),
          ]);
          return { detail, evidence, userSpec: userSpecFrom(messages) };
        }),
      ),
    null,
    [signature],
  );

  const runs: Run[] = useMemo(() => {
    const byId = new Map((enriched.data ?? []).map(e => [e.detail.id, e]));
    const ordered = [...items].sort((a, b) => a.created_at.localeCompare(b.created_at));
    const lastCapByTarget = new Map<string, number>();
    return ordered.map((c, i) => {
      const e = byId.get(c.id);
      const cap = e?.detail.estimate.capacity;
      // Deltas and trends compare finished runs with a full interval only; a stopped run is a lower bound.
      const capacity = c.status === 'FINISHED' ? cap?.point_rps ?? null : null;
      const lowerOnly = capacity == null ? cap?.lower_rps ?? null : null;
      const at = capAt(e?.evidence ?? []);
      const prev = c.target ? lastCapByTarget.get(c.target) : undefined;
      if (capacity != null && c.target) lastCapByTarget.set(c.target, capacity);
      const sources = Object.entries(e?.detail.field_sources ?? {}).filter(([k]) => !k.startsWith('target.'));
      const typed = (e?.userSpec?.specs ?? []).some((spec: Record<string, unknown>) => Object.keys(spec ?? {}).length > 0);
      const users = sources.filter(([, v]) => v === 'user').length + (typed ? 1 : 0);
      const origin: Origin = users && sources.some(([, v]) => v === 'default') ? 'mixed' : users ? 'user' : 'agent';
      const spec = specOf(e?.detail);
      return {
        n: i + 1,
        c,
        capacity,
        lowerOnly,
        p95: p95Of(at),
        errors: errorRateOf(at),
        delta: capacity != null && prev ? Math.round(((capacity - prev) / prev) * 100) : null,
        status: skullFor(c),
        origin,
        p95Target: spec?.slo.p95_latency_ms ?? null,
      };
    });
  }, [items, enriched.data]);

  const targets = Array.from(new Set(items.map(c => c.target).filter(Boolean))) as string[];
  const inTarget = runs.filter(r => targetFilter === 'all' || r.c.target === targetFilter);
  const filtered = inTarget.filter(r => statusFilter === 'all' || r.status === statusFilter).reverse();
  const trend = inTarget.filter(r => r.capacity != null || r.p95 != null).map(r => ({ run: `#${r.n}`, capacity: r.capacity, p95: r.p95, status: r.status }));
  const firstFail = inTarget.find(r => r.status === 'failure');
  const measured = inTarget.filter(r => r.capacity != null);
  const growth = measured.length > 1 ? Math.round(((measured[measured.length - 1].capacity! - measured[0].capacity!) / measured[0].capacity!) * 100) : null;
  const pair = compare.map(id => runs.find(r => r.c.id === id)).filter(Boolean) as Run[];
  const target300 = inTarget.find(r => r.p95Target != null)?.p95Target ?? null;

  const Dot = (props: { cx?: number; cy?: number; payload?: { status: SkullStatus } }) =>
    props.cx == null || props.cy == null || !props.payload ? null : <circle cx={props.cx} cy={props.cy} r={4} fill={DOT[props.payload.status]} />;

  return (
    <div style={{ padding: '40px 48px', maxWidth: 1200 }}>
      <PageHeader
        title="History"
        subtitle={`${targetFilter === 'all' ? 'All services' : serviceName(targetFilter)} · ${inTarget.length} runs`}
        right={
          pair.length === 2 ? (
            <div style={{ fontSize: 13, color: '#F2A93B', fontFamily: MONO }}>Comparing #{pair[0].n} ↔ #{pair[1].n}</div>
          ) : undefined
        }
      />

      <ErrorNote error={campaigns.error} prefix="Campaigns" />

      {pair.length === 2 && (
        <div className="atlas-card" style={{ marginBottom: 24, padding: '16px 20px', display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 16 }}>
          {[
            ['Capacity', pair.map(r => r.capacity), 'req/s'],
            ['p95 at capacity', pair.map(r => r.p95), 'ms'],
            ['Experiments', pair.map(r => r.c.experiments), ''],
          ].map(([label, [a, b], unit]) => {
            const d = a != null && b != null && a ? Math.round((((b as number) - (a as number)) / (a as number)) * 100) : null;
            return (
              <div key={label as string}>
                <div style={{ fontSize: 10, letterSpacing: '0.1em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif', marginBottom: 6 }}>{label as string}</div>
                <div style={{ fontFamily: MONO, fontSize: 14, color: colors.text }}>
                  {num(a as number, 1)} → {num(b as number, 1)} <span style={{ fontSize: 11, color: colors.textMuted }}>{unit as string}</span>
                </div>
                {d != null && <div style={{ fontFamily: MONO, fontSize: 12, color: d >= 0 ? '#2FD37A' : '#E0303F' }}>{d >= 0 ? '▲' : '▼'} {Math.abs(d)}%</div>}
              </div>
            );
          })}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end' }}>
            <button className="btn-ghost" style={{ fontSize: 11, padding: '5px 14px' }} onClick={() => setCompare([])}>Clear</button>
          </div>
        </div>
      )}

      {(firstFail || growth != null) && (
        <div className="atlas-card" style={{ marginBottom: 24, borderColor: firstFail ? 'rgba(224,48,63,0.25)' : 'rgba(47,211,122,0.25)', padding: '14px 20px', display: 'flex', alignItems: 'center', gap: 14 }}>
          <Skull status={firstFail ? 'failure' : 'healthy'} size="sm" />
          <span style={{ fontSize: 13, color: colors.textMuted }}>
            {firstFail && <>Run #{firstFail.n} ended {firstFail.c.stop_reason?.toLowerCase().replace(/_/g, ' ') ?? 'in failure'}. </>}
            {growth != null && <span style={{ color: colors.text }}>{measured.length} measured runs, capacity {growth >= 0 ? 'up' : 'down'} {Math.abs(growth)}% from first to latest.</span>}
          </span>
        </div>
      )}

      {trend.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 28 }}>
          {[
            { label: 'SLO Capacity (req/s)', key: 'capacity' as const, color: colors.text },
            { label: 'p95 Latency at Capacity (ms)', key: 'p95' as const, color: colors.textMuted },
          ].map(({ label, key, color }) => (
            <div key={key} className="atlas-card" style={{ padding: '18px 18px 12px' }}>
              <div style={{ fontSize: 11, letterSpacing: '0.12em', color: colors.textMuted, textTransform: 'uppercase', fontFamily: 'Playfair Display, serif', marginBottom: 14 }}>{label}</div>
              <ResponsiveContainer width="100%" height={130}>
                <LineChart data={trend} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
                  <CartesianGrid strokeDasharray="2 4" stroke={colors.border} />
                  <XAxis dataKey="run" {...chartAxis(colors)} />
                  <YAxis {...chartAxis(colors)} width={40} />
                  {key === 'p95' && target300 != null && <ReferenceLine y={target300} stroke="#E0303F" strokeDasharray="4 4" strokeWidth={1} strokeOpacity={0.5} />}
                  <Tooltip {...chartTooltip(colors)} />
                  <Line type="linear" dataKey={key} stroke={color} strokeWidth={1.5} dot={<Dot />} activeDot={{ r: 4 }} connectNulls isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ))}
        </div>
      )}

      <div style={{ display: 'flex', gap: 10, marginBottom: 16, alignItems: 'center', flexWrap: 'wrap' }}>
        <span style={{ fontSize: 11, color: colors.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: 'Playfair Display, serif' }}>Filter:</span>
        {(['all', 'healthy', 'warning', 'failure', 'running'] as const).map(s => (
          <button
            key={s}
            onClick={() => setStatusFilter(s)}
            style={{
              background: statusFilter === s ? `${colors.text}14` : 'transparent', border: `1px solid ${statusFilter === s ? colors.borderStrong : colors.border}`,
              borderRadius: 3, padding: '4px 14px', fontSize: 11, letterSpacing: '0.08em', textTransform: 'uppercase', cursor: 'pointer', fontFamily: 'Playfair Display, serif',
              color: s === 'healthy' ? '#2FD37A' : s === 'warning' ? '#F2A93B' : s === 'failure' ? '#E0303F' : colors.text,
            }}
          >
            {s === 'healthy' ? 'pass' : s === 'warning' ? 'warn' : s === 'failure' ? 'fail' : s === 'running' ? 'live' : s}
          </button>
        ))}
        {targets.length > 1 && (
          <select className="atlas-input" style={{ width: 240, padding: '4px 10px', fontSize: 12 }} value={targetFilter} onChange={e => setTargetFilter(e.target.value)}>
            <option value="all">All services</option>
            {targets.map(t => <option key={t} value={t}>{serviceName(t)} ({imageTag(t)})</option>)}
          </select>
        )}
        <span style={{ fontSize: 11, color: colors.textMuted, marginLeft: 'auto' }}>Select two runs to compare</span>
      </div>

      {!campaigns.loading && items.length === 0 ? (
        <EmptyState title="No runs yet" body="Campaigns you start appear here." />
      ) : (
        <div className="atlas-card" style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ borderBottom: `1px solid ${colors.border}` }}>
                {['Compare', 'Run', 'Date', 'Tag', 'Campaign', 'Capacity', 'p95', 'Errors', 'Delta', 'Status', 'Plan', ''].map((col, i) => (
                  <th key={i} style={{ padding: '11px 14px', textAlign: 'left', fontSize: 10, color: colors.textMuted, fontWeight: 400, letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: 'Playfair Display, serif', whiteSpace: 'nowrap' }}>{col}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map((run, i) => {
                const selected = compare.includes(run.c.id);
                return (
                  <tr key={run.c.id} style={{ borderBottom: i < filtered.length - 1 ? `1px solid ${colors.border}` : 'none', background: selected ? `${colors.text}0A` : 'transparent' }}>
                    <td style={{ padding: '11px 14px' }}>
                      <input
                        type="checkbox"
                        checked={selected}
                        onChange={() => setCompare(prev => (selected ? prev.filter(id => id !== run.c.id) : [...prev, run.c.id].slice(-2)))}
                        style={{ accentColor: colors.text }}
                      />
                    </td>
                    <td style={{ padding: '11px 14px', fontFamily: MONO, fontSize: 13, color: colors.text }}>#{run.n}</td>
                    <td style={{ padding: '11px 14px', fontSize: 12, color: colors.textMuted, whiteSpace: 'nowrap' }}>{dateTime(run.c.created_at)}</td>
                    <td style={{ padding: '11px 14px', fontFamily: MONO, fontSize: 12, color: colors.textMuted }}>{imageTag(run.c.target)}</td>
                    <td style={{ padding: '11px 14px', fontSize: 12, color: colors.text, maxWidth: 260 }}>{run.c.title || serviceName(run.c.target)}</td>
                    <td style={{ padding: '11px 14px', fontFamily: MONO, fontSize: 13, color: colors.text, whiteSpace: 'nowrap' }}>
                      {run.capacity != null ? num(run.capacity, 1) : run.lowerOnly != null ? `≥ ${num(run.lowerOnly)}` : '—'}{' '}
                      <span style={{ fontSize: 10, color: colors.textMuted }}>req/s</span>
                    </td>
                    <td style={{ padding: '11px 14px', fontFamily: MONO, fontSize: 13, whiteSpace: 'nowrap', color: run.p95 != null && run.p95Target != null && run.p95 > run.p95Target * 0.8 ? '#F2A93B' : colors.text }}>
                      {run.p95 == null ? '—' : `${num(run.p95)}ms`}
                    </td>
                    <td style={{ padding: '11px 14px', fontFamily: MONO, fontSize: 13, color: colors.textMuted }}>{run.errors == null ? '—' : `${(run.errors * 100).toFixed(2)}%`}</td>
                    <td style={{ padding: '11px 14px', fontFamily: MONO, fontSize: 13, whiteSpace: 'nowrap' }}>
                      {run.delta != null && run.delta !== 0 ? (
                        <span style={{ color: run.delta > 0 ? '#2FD37A' : '#E0303F' }}>{run.delta > 0 ? '▲' : '▼'} {Math.abs(run.delta)}%</span>
                      ) : (
                        <span style={{ color: colors.textMuted }}>{run.capacity != null ? 'baseline' : '—'}</span>
                      )}
                    </td>
                    <td style={{ padding: '11px 14px' }}><SkullBadge status={run.status} /></td>
                    <td style={{ padding: '11px 14px' }}><OriginBadge origin={run.origin} /></td>
                    <td style={{ padding: '11px 14px' }}>
                      <button className="btn-ghost" style={{ padding: '4px 12px', fontSize: 11 }} onClick={() => navigate(campaignRoute(run.c))}>View</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div style={{ marginTop: 14, display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: colors.textMuted }}>
        <span style={{ width: 12, height: 1, background: colors.textMuted, display: 'inline-block' }} />
        Dot colour on the trend charts is the run's status (pass / warn / fail).
      </div>
    </div>
  );
}
