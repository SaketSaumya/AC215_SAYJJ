// Owner: Lareina (Jiayu). One row per experiment: the plan, policy decisions, run and measured evidence.
import { FailureNotice } from '../../components/FailureNotice';
import { experimentProblems } from '../../lib/readable';
import { Fragment, useState } from 'react';
import { useTheme } from '../../context/ThemeContext';
import { SkullBadge } from '../../components/Skull';
import { MONO, SectionLabel, Table, td } from '../../components/ui';
import { errorRateOf, p95Of, sloVerdict } from '../../lib/campaign';
import { num, shortId } from '../../lib/format';
import type { Experiment } from '../../api/types';

export function ExperimentsTable({ experiments }: { experiments: Experiment[] }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState<string | null>(null);

  return (
    <Table columns={['#', 'Rate', 'Duration', 'Status', 'Achieved', 'p95', 'Errors', 'Quality', 'SLO', '']}>
      {experiments.map(x => {
        const verdict = sloVerdict(x.evidence);
        const p95 = p95Of(x.evidence);
        const err = errorRateOf(x.evidence);
        const load = x.spec.load ?? {};
        return (
          <Fragment key={x.id}>
            <tr
              style={{ borderBottom: `1px solid ${colors.border}`, cursor: 'pointer', background: open === x.id ? `${colors.text}08` : 'transparent' }}
              onClick={() => setOpen(open === x.id ? null : x.id)}
            >
              <td style={{ ...td, fontFamily: MONO, color: colors.text }}>#{x.iteration}</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.text, whiteSpace: 'nowrap' }}>{num(load.rate_rps)} <span style={{ fontSize: 10, color: colors.textMuted }}>req/s</span></td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{load.duration_seconds ?? '—'}s{load.warmup_seconds ? ` +${load.warmup_seconds}` : ''}</td>
              <td style={{ ...td, fontFamily: MONO, color: x.status === 'FAILED' ? '#E0303F' : colors.text }}>{x.status}<FailureNotice compact problems={experimentProblems(x)} /></td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{num(x.evidence?.achieved_rps, 1)}</td>
              <td style={{ ...td, fontFamily: MONO, color: verdict === 'FAIL' ? '#E0303F' : colors.text }}>{p95 == null ? '—' : `${num(p95)}ms`}</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{err == null ? '—' : `${(err * 100).toFixed(2)}%`}</td>
              <td style={{ ...td, fontFamily: MONO, color: colors.textMuted }}>{x.evidence?.quality?.status ?? '—'}</td>
              <td style={td}>{verdict ? <SkullBadge status={verdict === 'PASS' ? 'healthy' : 'failure'} /> : <span style={{ color: colors.textMuted }}>—</span>}</td>
              <td style={{ ...td, color: colors.textMuted }}>{open === x.id ? '▴' : '▾'}</td>
            </tr>
            {open === x.id && (
              <tr style={{ borderBottom: `1px solid ${colors.border}`, background: `${colors.text}05` }}>
                <td colSpan={10} style={{ padding: '16px 20px' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, fontSize: 12, color: colors.textMuted, lineHeight: 1.6 }}>
                    <div>
                      <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>Plan (Planning Agent)</SectionLabel>
                      {x.spec.hypothesis && <div style={{ color: colors.text }}>Hypothesis: {x.spec.hypothesis}</div>}
                      {x.justification?.rationale && <div>Rationale: {x.justification.rationale}</div>}
                      <div style={{ fontFamily: MONO, fontSize: 11 }}>
                        {load.executor ?? 'executor ?'} · VUs {load.pre_allocated_vus ?? '?'}–{load.max_vus ?? '?'}
                      </div>
                    </div>
                    <div>
                      <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>Policy + Run</SectionLabel>
                      {x.policy_decisions.map((d, i) => (
                        <div key={i} style={{ fontFamily: MONO, fontSize: 11, color: d.status === 'APPROVED' ? '#2FD37A' : '#F2A93B' }}>
                          attempt {d.attempt}: {d.status}
                          {d.reason ? ` · ${d.reason}` : ''}
                          {d.authorized_plan?.authorization?.policy_version ? ` · policy ${d.authorized_plan.authorization.policy_version}` : ''}
                        </div>
                      ))}
                      {x.runs.map(r => (
                        <div key={r.run_id} style={{ fontFamily: MONO, fontSize: 11 }}>
                          run {shortId(r.run_id)}: {r.status}
                          {r.result?.exit_code != null ? ` · exit ${r.result.exit_code}` : ''}
                          {r.container_id ? ` · ${r.container_id}` : ''}
                          {r.reason ? ` · ${r.reason}` : ''}
                        </div>
                      ))}
                      {x.feedback?.findings?.map((f, i) => (
                        <div key={i} style={{ color: colors.text, marginTop: 4 }}>↳ {f}</div>
                      ))}
                    </div>
                  </div>
                </td>
              </tr>
            )}
          </Fragment>
        );
      })}
    </Table>
  );
}
