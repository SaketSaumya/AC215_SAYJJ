// Owner: Jiaqing (Remi). "What ATLAS understood": the resolved spec, grouped, with where each part came from.
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel, SourceBadge, type Source } from '../../components/ui';
import type { CampaignSpec } from '../../api/types';

export function UnderstoodCard({ spec, sources, pending, missing }: {
  spec?: CampaignSpec | null;
  sources?: Record<string, Source>;
  pending?: boolean;
  missing?: string[];
}) {
  const { colors } = useTheme();
  const sections = spec
    ? [
        {
          label: 'Target', src: sources?.target ?? 'AGENT',
          items: [
            [spec.target.type, ''],
            [spec.target.image ?? spec.target.url ?? (spec.target.upload ? 'Uploaded Docker image' : '—'), spec.target.port ? `port ${spec.target.port}` : ''],
            ...(spec.target.health_path ? [[`health ${spec.target.health_path}`, '']] : []),
          ],
        },
        {
          label: 'Objective & SLO', src: sources?.slo ?? 'AGENT',
          items: [
            [spec.objective.type, ''],
            ...(spec.slo.p95_latency_ms != null ? [[`p95 ≤ ${spec.slo.p95_latency_ms} ms`, 'slo']] : []),
            ...(spec.slo.p99_latency_ms != null ? [[`p99 ≤ ${spec.slo.p99_latency_ms} ms`, 'slo']] : []),
            ...(spec.slo.max_error_rate != null ? [[`errors ≤ ${+(spec.slo.max_error_rate * 100).toFixed(3)}%`, 'slo']] : []),
          ],
        },
        {
          label: 'Workload', src: sources?.workload ?? 'AGENT',
          items: [
            [`${spec.workload.method} ${spec.workload.path}`, 'workload'],
            ...(spec.workload.target_rps != null ? [[`${spec.workload.target_rps} req/s`, 'target']] : []),
          ],
        },
        {
          label: 'Limits', src: sources?.constraints ?? 'DEFAULT',
          items: [
            [`≤ ${spec.constraints.execution.max_rps ?? '—'} req/s`, 'max_rps'],
            [`${spec.constraints.budget.max_experiments ?? '—'} experiments · $${spec.constraints.budget.max_cost_usd ?? '—'}`, 'budget'],
          ],
        },
      ]
    : [];

  return (
    <div className="atlas-card" style={{ padding: '18px 20px', alignSelf: 'start' }}>
      <SectionLabel style={{ marginBottom: 14 }}>What ATLAS Understood</SectionLabel>
      {!spec && (
        <div style={{ fontSize: 12, color: colors.textMuted, lineHeight: 1.6 }}>
          {pending ? 'The Request Understanding Agent is reading your request…' : 'Describe the service and continue; the agent turns it into a test spec here.'}
          {missing && missing.length > 0 && (
            <div style={{ marginTop: 10, color: '#F2A93B', fontFamily: 'JetBrains Mono, monospace', fontSize: 11 }}>missing: {missing.join(', ')}</div>
          )}
        </div>
      )}
      {sections.map((section, si) => (
        <div key={si} style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
            <span style={{ fontSize: 11, color: colors.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: 'Playfair Display, serif' }}>{section.label}</span>
            <SourceBadge source={section.src} />
          </div>
          {section.items.map(([item, note], j) => (
            <div key={j} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, padding: '5px 0', borderBottom: `1px solid ${colors.border}` }}>
              <span style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: 11, color: colors.text, wordBreak: 'break-all' }}>{item}</span>
              <span style={{ fontSize: 10, color: colors.textMuted, fontFamily: 'JetBrains Mono, monospace', whiteSpace: 'nowrap' }}>{note}</span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
