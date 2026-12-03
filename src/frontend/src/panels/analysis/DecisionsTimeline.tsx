// Owner: Yuanke. Stop Evaluator decisions per round and Policy Validator decisions per experiment.
import { useTheme } from '../../context/ThemeContext';
import { MONO, SectionLabel, Table, td } from '../../components/ui';
import { num, pct } from '../../lib/format';
import type { PolicyDecision, StopDecision } from '../../api/types';

export function StopDecisionsList({ decisions }: { decisions: StopDecision[] }) {
  const { colors } = useTheme();
  if (!decisions.length) return <div style={{ fontSize: 12, color: colors.textMuted }}>No stop decisions yet.</div>;
  return (
    <div className="atlas-card" style={{ padding: '6px 0' }}>
      {decisions.map((d, i) => {
        const stop = d.decision === 'STOP';
        const cap = d.estimate?.capacity;
        return (
          <div key={i} style={{ display: 'flex', gap: 16, padding: '10px 18px', borderBottom: i < decisions.length - 1 ? `1px solid ${colors.border}` : 'none', alignItems: 'baseline' }}>
            <span style={{ fontFamily: MONO, fontSize: 12, color: colors.textMuted, minWidth: 64 }}>round {d.iteration}</span>
            <span style={{ fontFamily: MONO, fontSize: 12, color: stop ? 'var(--atlas-warn)' : 'var(--atlas-ok)', minWidth: 80 }}>{d.decision}</span>
            <span style={{ fontSize: 12, color: colors.text, flex: 1 }}>
              {d.explanation}
              {d.reason ? <span style={{ color: colors.textMuted }}> · {d.reason}</span> : null}
            </span>
            {cap && (
              <span style={{ fontFamily: MONO, fontSize: 11, color: colors.textMuted, whiteSpace: 'nowrap' }}>
                {cap.lower_rps == null ? 'no passing rate yet' : cap.upper_rps == null ? `≥ ${num(cap.lower_rps)} req/s` : `${num(cap.lower_rps)}–${num(cap.upper_rps)} req/s`}
                {cap.relative_width != null ? ` (${pct(cap.relative_width, 0)})` : ''}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function PolicyDecisionsTable({ decisions }: { decisions: PolicyDecision[] }) {
  const { colors } = useTheme();
  if (!decisions.length) return <div style={{ fontSize: 12, color: colors.textMuted }}>No policy decisions yet.</div>;
  return (
    <>
      <SectionLabel style={{ margin: '24px 0 12px' }}>Policy Decisions</SectionLabel>
      <Table columns={['Experiment', 'Attempt', 'Decision', 'Reason', 'Policy']}>
        {decisions.map((d, i) => (
          <tr key={i} style={{ borderBottom: i < decisions.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
            <td style={{ ...td, fontFamily: MONO, color: colors.text }}>#{d.iteration ?? '—'}</td>
            <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{d.attempt}</td>
            <td style={{ ...td, fontFamily: MONO, color: d.status === 'APPROVED' ? 'var(--atlas-ok)' : d.status === 'DEFERRED' ? 'var(--atlas-warn)' : 'var(--atlas-bad)' }}>{d.status}</td>
            <td style={{ ...td, color: colors.textMuted }}>{d.reason ?? (d.violations?.join(', ') || '—')}</td>
            <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{d.authorized_plan?.authorization?.policy_version ?? '—'}</td>
          </tr>
        ))}
      </Table>
    </>
  );
}
