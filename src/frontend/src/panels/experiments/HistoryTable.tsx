// Owner: Lareina (Jiayu). The Planning Agent's history: PlanningContext.history, read from the evidence store
// (MongoDB) by the coordinator before every planning call.
import { useTheme } from '../../context/ThemeContext';
import { AtlasBadge } from '../../components/Atlas';
import { MONO, Table, td } from '../../components/ui';
import { num } from '../../lib/format';
import type { ExperimentSummary } from '../../api/types';

export function HistoryTable({ history }: { history: ExperimentSummary[] }) {
  const { colors } = useTheme();
  if (!history.length) return <div style={{ fontSize: 12, color: colors.textMuted }}>No history yet: the first round plans without any.</div>;
  return (
    <Table columns={['#', 'Status', 'Proposed', 'Measured', 'p95', 'Errors', 'SLO', 'What the planner is told']}>
      {history.map((h, i) => (
        <tr key={h.experiment_id} style={{ borderBottom: i < history.length - 1 ? `1px solid ${colors.border}` : 'none' }}>
          <td style={{ ...td, fontFamily: MONO, color: colors.text }}>#{h.iteration}</td>
          <td style={{ ...td, fontFamily: MONO, color: h.status === 'REJECTED' || h.status === 'FAILED' ? 'var(--atlas-warn)' : colors.text }}>{h.status}</td>
          <td style={{ ...td, fontFamily: MONO, color: colors.textMuted, whiteSpace: 'nowrap' }}>
            {h.proposal.load.rate_rps} req/s × {h.proposal.load.duration_seconds}s
          </td>
          <td style={{ ...td, fontFamily: MONO, color: colors.text, whiteSpace: 'nowrap' }}>
            {h.offered_rps == null ? '—' : `${num(h.offered_rps)} → ${num(h.achieved_rps, 1)}`}
          </td>
          <td style={{ ...td, fontFamily: MONO, color: colors.text }}>{h.p95_latency_ms == null ? '—' : `${num(h.p95_latency_ms)}ms`}</td>
          <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{h.error_rate == null ? '—' : `${(h.error_rate * 100).toFixed(2)}%`}</td>
          <td style={td}>{h.slo_passed == null ? <span style={{ color: colors.textMuted }}>—</span> : <AtlasBadge status={h.slo_passed ? 'healthy' : 'failure'} />}</td>
          <td style={{ ...td, color: colors.textMuted, lineHeight: 1.5 }}>
            {h.rejection ? <span style={{ color: 'var(--atlas-warn)' }}>Rejected: {h.rejection}. </span> : null}
            {[...h.findings, ...h.recommendations].join(' ') || '—'}
          </td>
        </tr>
      ))}
    </Table>
  );
}
