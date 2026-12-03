// "Services": one row per tested target, built from the user's campaigns (GET /campaigns) plus approved targets
// (GET /targets). Capacity is the latest finished campaign's estimate; trend compares it with the previous one for the same request.
import { useMemo } from 'react';
import { useTheme } from '../context/ThemeContext';
import { Atlas, AtlasBadge } from '../components/Atlas';
import { EmptyState, ErrorNote, MONO, PageHeader, StatStrip } from '../components/ui';
import { usePoll } from '../api/hooks';
import { campaignsApi } from '../api/campaigns';
import { provisioningApi } from '../api/provisioning';
import type { CampaignSummary } from '../api/types';
import { campaignRoute, imageTag, parseCapacity, serviceName, healthFor, PHASE_TEXT, type HealthStatus } from '../lib/campaign';
import { num, relTime } from '../lib/format';
import { navigate, paths } from '../lib/router';

interface ServiceRow {
  target: string;
  name: string;
  tag: string;
  latest?: CampaignSummary;
  capacity: number | null;
  trend: number | null;
  status: HealthStatus;
  runs: number;
}

function buildRows(campaigns: CampaignSummary[], seeded: string[]): ServiceRow[] {
  const byTarget = new Map<string, CampaignSummary[]>();
  for (const c of campaigns) {
    if (!c.target) continue;
    byTarget.set(c.target, [...(byTarget.get(c.target) ?? []), c]);
  }
  for (const t of seeded) if (!byTarget.has(t)) byTarget.set(t, []);

  return [...byTarget.entries()]
    .map(([target, list]) => {
      const sorted = [...list].sort((a, b) => b.created_at.localeCompare(a.created_at));
      const measured = sorted.filter(c => c.status === 'FINISHED' && parseCapacity(c.headline) != null);
      const capacity = measured[0] ? parseCapacity(measured[0].headline) : null;
      const earlier = measured.slice(1).find(c => c.endpoint === measured[0].endpoint); // same request only
      const previous = earlier ? parseCapacity(earlier.headline) : null;
      return {
        target,
        name: serviceName(target),
        tag: imageTag(target),
        latest: sorted[0],
        capacity,
        trend: capacity != null && previous ? Math.round(((capacity - previous) / previous) * 100) : null,
        status: sorted[0] ? healthFor(sorted[0]) : 'idle',
        runs: sorted.length,
      } satisfies ServiceRow;
    })
    .sort((a, b) => (b.latest?.created_at ?? '').localeCompare(a.latest?.created_at ?? ''));
}

export function Home() {
  const { colors } = useTheme();
  const campaigns = usePoll(() => campaignsApi.list(), 5000, []);
  const targets = usePoll(provisioningApi.targets, null, []);

  const items = useMemo(() => campaigns.data?.items ?? [], [campaigns.data]);
  const seeded = useMemo(() => (targets.data?.items ?? []).map(t => t.target.image ?? t.target.url ?? '').filter(Boolean), [targets.data]);
  const rows = useMemo(() => buildRows(items, seeded), [items, seeded]);

  const finished = items.filter(c => c.status !== 'ACTIVE');
  const passing = finished.filter(c => c.health === 'green').length;
  const failing = finished.filter(c => c.health === 'red').length;
  const capacities = rows.map(r => r.capacity).filter((c): c is number => c != null);
  const avg = capacities.length ? capacities.reduce((a, b) => a + b, 0) / capacities.length : null;
  const regression = rows.find(r => r.trend != null && r.trend <= -10);
  const active = items.filter(c => c.status === 'ACTIVE');
  const lastRun = items.reduce<string | undefined>((latest, c) => (!latest || c.created_at > latest ? c.created_at : latest), undefined);
  const pct = (n: number) => (finished.length ? `${Math.round((n / finished.length) * 100)}%` : '—');

  return (
    <div style={{ padding: 'var(--page-y) var(--page-x)', maxWidth: 1200 }}>
      <PageHeader
        title="Services"
        subtitle={`${rows.length} service${rows.length === 1 ? '' : 's'} · ${items.length ? `last run ${relTime(lastRun)}` : 'no runs yet'}`}
        right={<button className="btn-primary" onClick={() => navigate(paths.newTest())}>New Test</button>}
      />

      <ErrorNote error={campaigns.error} prefix="Campaigns" />

      <StatStrip
        items={[
          { label: 'Total Runs', value: items.length, sub: 'all time' },
          { label: 'Passing', value: passing, sub: pct(passing), color: 'var(--atlas-ok)' },
          { label: 'Failing', value: failing, sub: pct(failing), color: 'var(--atlas-bad)' },
          { label: 'Avg Capacity', value: avg == null ? '—' : `${num(avg, 1)} req/s`, sub: 'latest per service' },
        ]}
      />

      {active.length > 0 && (
        <div className="atlas-card" style={{ marginBottom: 24, borderColor: 'color-mix(in srgb, var(--atlas-ok) 30%, transparent)', padding: '14px 20px', display: 'flex', alignItems: 'center', gap: 14 }}>
          <Atlas status="running" size="sm" pulse />
          <span style={{ fontSize: 13, color: colors.textMuted }}>
            <span style={{ fontFamily: 'var(--font-display)', color: 'var(--atlas-ok)', letterSpacing: '0.06em' }}>{active.length} active</span>
            <span style={{ marginLeft: 8 }}>
              {serviceName(active[0].target)} · {PHASE_TEXT[active[0].phase]}
            </span>
          </span>
          <button className="btn-ghost" style={{ marginLeft: 'auto', padding: '5px 14px', fontSize: 11 }} onClick={() => navigate(campaignRoute(active[0]))}>
            {active[0].phase === 'NEEDS_INPUT' || active[0].phase === 'AWAITING_APPROVAL' ? 'Continue' : 'Watch Live'}
          </button>
        </div>
      )}

      {!campaigns.loading && rows.length === 0 && (
        <EmptyState
          title="No services tested yet"
          body="Start a test against a container image or a running endpoint. The sample QuickPizza target is pre-approved."
          action={<button className="btn-primary" onClick={() => navigate(paths.newTest())}>New Test</button>}
        />
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
        {rows.map((svc, i) => (
          <div
            key={svc.target}
            className="atlas-card svc-row"
            style={{
              cursor: 'pointer',
              borderRadius: rows.length === 1 ? 4 : i === 0 ? '4px 4px 0 0' : i === rows.length - 1 ? '0 0 4px 4px' : 0,
              borderBottom: i < rows.length - 1 ? `1px solid ${colors.border}` : undefined,
            }}
            onMouseEnter={e => (e.currentTarget.style.background = colors.surfaceHover)}
            onMouseLeave={e => (e.currentTarget.style.background = colors.surface)}
            onClick={() => navigate(svc.latest ? campaignRoute(svc.latest) : paths.newTest(svc.target))}
          >
            <div style={{ minWidth: 0 }}>
              <div style={{ fontFamily: MONO, fontSize: 14, color: colors.text, marginBottom: 3 }}>{svc.name}</div>
              <div style={{ fontSize: 12, color: colors.textMuted, display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', minWidth: 0 }} title={svc.target}>{svc.target.replace(/:[^/:]+$/, '')}</span>
                <span style={{ color: colors.borderStrong }}>·</span>
                <span style={{ fontFamily: MONO, fontSize: 11, background: `${colors.text}0F`, padding: '1px 6px', borderRadius: 2, minWidth: 0, maxWidth: '14ch', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flexShrink: 1 }} title={svc.tag}>{svc.tag}</span>
              </div>
            </div>
            <div style={{ fontSize: 12, color: colors.textMuted }}>
              <div style={{ color: colors.text, fontSize: 13 }}>{svc.latest ? relTime(svc.latest.created_at) : 'never'}</div>
              <div>{svc.runs} run{svc.runs === 1 ? '' : 's'}</div>
            </div>
            <div>
              <div style={{ fontFamily: MONO, fontSize: 14, color: colors.text }}>{svc.capacity == null ? '—' : `${num(svc.capacity, 1)} req/s`}</div>
              <div style={{ fontSize: 11, color: colors.textMuted }}>SLO capacity</div>
            </div>
            <div>
              {svc.trend != null && svc.trend !== 0 ? (
                <span style={{ fontFamily: MONO, fontSize: 13, color: svc.trend > 0 ? 'var(--atlas-ok)' : 'var(--atlas-bad)' }}>
                  {svc.trend > 0 ? '▲' : '▼'} {Math.abs(svc.trend)}%
                </span>
              ) : (
                <span style={{ fontFamily: MONO, fontSize: 13, color: colors.textMuted }}>—</span>
              )}
              <div style={{ fontSize: 11, color: colors.textMuted }}>vs prev run</div>
            </div>
            <div><AtlasBadge status={svc.status} /></div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                className="btn-ghost"
                style={{ padding: '6px 14px', fontSize: 11 }}
                onClick={e => {
                  e.stopPropagation();
                  navigate(paths.newTest(svc.target));
                }}
              >
                Test
              </button>
            </div>
          </div>
        ))}
      </div>

      {regression && (
        <div className="atlas-card" style={{ marginTop: 24, borderColor: 'color-mix(in srgb, var(--atlas-warn) 30%, transparent)', padding: '14px 20px', display: 'flex', alignItems: 'center', gap: 14 }}>
          <Atlas status="warning" size="sm" />
          <div>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: 13, color: 'var(--atlas-warn)', letterSpacing: '0.06em' }}>Regression detected</span>
            <span style={{ fontSize: 13, color: colors.textMuted, marginLeft: 8 }}>
              {regression.name} capacity dropped {Math.abs(regression.trend!)}% since the previous run
            </span>
          </div>
          <button
            className="btn-ghost"
            style={{ marginLeft: 'auto', padding: '5px 14px', fontSize: 11, color: 'var(--atlas-warn)', borderColor: 'color-mix(in srgb, var(--atlas-warn) 40%, transparent)' }}
            onClick={() => regression.latest && navigate(paths.results(regression.latest.id))}
          >
            View
          </button>
        </div>
      )}
    </div>
  );
}
