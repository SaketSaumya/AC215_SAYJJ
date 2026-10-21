import { FailureNotice } from '../components/FailureNotice';
import { campaignProblems } from '../lib/readable';
import { useState } from 'react';
import { useTheme } from '../context/ThemeContext';
import { ErrorNote, PageHeader, Table, td, MONO } from '../components/ui';
import { campaignsApi } from '../api/campaigns';
import { usePoll } from '../api/hooks';
import { evidenceUsable, errorRateOf, p95Of, PHASE_TEXT, STOP_REASON_TEXT, LIVE_STAGES, stageIndex, specOf, sloVerdict } from '../lib/campaign';
import { num, pct, shortId } from '../lib/format';
import { navigate, paths } from '../lib/router';

export function RequestResults({ campaignId }: { campaignId: string }) {
  const { colors } = useTheme();
  const [finished, setFinished] = useState(false);
  const group = usePoll(async () => {
    const result = await campaignsApi.group(campaignId);
    setFinished(result.items.length > 0 && result.items.every(x => x.campaign.status !== 'ACTIVE'));
    return result;
  }, finished ? null : 1500, [campaignId]);
  const items = group.data?.items ?? [];
  const complete = items.filter(x => x.campaign.status !== 'ACTIVE').length;
  return <div style={{ padding: '32px clamp(16px, 4vw, 48px)', maxWidth: 1500 }}>
    <PageHeader title="Request overview" subtitle={`${complete} of ${items.length} campaigns finished · ${finished ? 'Results ready' : 'Progress updates automatically'}`} />
    <ErrorNote error={group.error} prefix="Campaign group" />
    {group.loading && <p>Loading campaigns…</p>}
    {group.error && <button className="btn-ghost" onClick={group.refresh}>Retry</button>}
    {group.data && <p style={{ color: colors.textMuted, fontSize: 13 }}>All campaigns from request {shortId(group.data.session_id)}. Each has its own sandbox and load test. Rates are requests per second.</p>}
    {group.data && <div style={{ overflowX: 'auto' }}><Table columns={['Campaign', 'Progress / outcome', 'Requested rps', 'Achieved rps', 'p95 ms', 'HTTP errors']}>
      {items.map(({ campaign: c, experiments }) => {
        const e = [...experiments].reverse().find(x => x.evidence)?.evidence;
        const spec = specOf(c);
        const wanted = spec?.workload.target_rps ?? e?.offered_rps ?? c.round?.authorized_plan?.experiment_spec?.load?.rate_rps;
        const active = c.status === 'ACTIVE';
        const incomplete = !!e && !evidenceUsable(e);
        const shortfall = incomplete && e?.achieved_rps != null && e?.offered_rps != null && e.achieved_rps < 0.9 * e.offered_rps;
        const outcome = active ? (c.stop_requested ? 'Stopping' : PHASE_TEXT[c.phase]) : c.status === 'CANCELLED' ? 'Stopped by you' : c.status === 'FAILED' ? 'Campaign failed' : incomplete ? (shortfall ? 'Target load not achieved' : 'Measurement incomplete') : c.stop_reason === 'OBJECTIVE_REACHED' && spec?.objective.type === 'performance_characterization' ? (sloVerdict(e) === 'FAIL' ? 'Measured · SLO violated' : 'Target achieved') : STOP_REASON_TEXT[c.stop_reason ?? 'FAILURE'];
        const color = active ? colors.text : incomplete ? '#F2A93B' : c.health === 'green' ? '#2FD37A' : '#E0303F';
        return <tr key={c.id} style={{ borderBottom: `1px solid ${colors.border}` }}>
          <td style={{ ...td, padding: 12, minWidth: 110 }}><button className="atlas-link" style={{ background: 'none', border: 0, color: colors.text, padding: 0, cursor: 'pointer' }} onClick={() => navigate(active ? paths.live(c.id) : paths.results(c.id))}><strong>Test {c.campaign_index + 1} ↗</strong></button><div style={{ color: colors.textMuted, marginTop: 8 }}>{c.endpoint ?? 'Resolving request'}</div><div style={{ color: colors.textMuted, fontSize: 10, marginTop: 6 }}>{shortId(c.id)} · {c.experiments} experiment(s)</div></td>
          <td style={{ ...td, padding: 12, minWidth: 170 }}><strong style={{ color }}>{outcome}</strong><div style={{ color: colors.textMuted, fontSize: 10, marginTop: 6 }}>{e?.quality?.status === 'VALID' ? 'Measurement complete' : e?.quality ? 'Measurement incomplete' : active ? 'Awaiting measurement' : 'No measurements recorded'}</div>
            {active && <div style={{ display: 'flex', gap: 3, marginTop: 12 }} aria-label={PHASE_TEXT[c.phase]}>{LIVE_STAGES.map((s, i) => <span key={s.label} title={s.label} style={{ width: 24, height: 4, background: i <= stageIndex(c.phase) ? '#2FD37A' : colors.border }} />)}</div>}
            {incomplete && <div style={{ fontSize: 11, color: colors.textMuted, maxWidth: 260, marginTop: 8 }}>Successful responses alone do not prove the requested load was reached.</div>}
            <FailureNotice compact problems={campaignProblems(c, experiments)} />
          </td>
          <td style={{ ...td, padding: 12, whiteSpace: 'nowrap', fontFamily: MONO }}>{num(wanted)}</td>
          <td style={{ ...td, padding: 12, whiteSpace: 'nowrap', fontFamily: MONO }}>{num(e?.achieved_rps, 1)}</td>
          <td style={{ ...td, padding: 12, whiteSpace: 'nowrap', fontFamily: MONO }}>{num(p95Of(e), 2)}</td>
          <td style={{ ...td, padding: 12, whiteSpace: 'nowrap', fontFamily: MONO }}>{pct(errorRateOf(e), 2)}</td>
        </tr>;
      })}
    </Table></div>}
    {items.length > 1 && <p style={{ color: colors.textMuted, fontSize: 12, marginTop: 20 }}>Parallel tests share your laptop’s resources. Compare these measurements in that context.</p>}
  </div>;
}
