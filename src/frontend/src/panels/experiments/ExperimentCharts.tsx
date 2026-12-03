// Owner: Lareina (Jiayu), with Yuanke's evidence. Live charts, one point per experiment of the campaign.
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel, chartAxis, chartTooltip } from '../../components/ui';
import { errorRateOf, p95Of } from '../../lib/campaign';
import type { CampaignSpec, Experiment } from '../../api/types';

export function experimentSeries(experiments: Experiment[]) {
  return experiments
    .filter(x => x.evidence || x.spec.load?.rate_rps != null)
    .map(x => {
      const err = errorRateOf(x.evidence);
      return {
        label: `#${x.iteration}`,
        requested: x.spec.load?.rate_rps ?? null,
        achieved: x.evidence?.achieved_rps ?? null,
        p95: p95Of(x.evidence),
        errPct: err == null ? null : +(err * 100).toFixed(3),
      };
    });
}

export function ExperimentCharts({ experiments, spec }: { experiments: Experiment[]; spec?: CampaignSpec }) {
  const { colors } = useTheme();
  const data = experimentSeries(experiments);
  const target = spec?.slo?.p95_latency_ms ?? null;
  const errBudget = spec?.slo?.max_error_rate != null ? spec.slo.max_error_rate * 100 : null;
  const axis = chartAxis(colors);
  const tooltip = chartTooltip(colors);
  const maxP95 = Math.max(target ?? 0, ...data.map(d => d.p95 ?? 0));

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginBottom: 24 }}>
      <div className="atlas-card" style={{ padding: '20px 20px 12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
          <SectionLabel>p95 Latency per Experiment</SectionLabel>
          <div style={{ display: 'flex', gap: 16, fontSize: 11, fontFamily: 'var(--font-mono)', color: colors.textMuted }}>
            {target != null && <span style={{ color: 'var(--atlas-bad)' }}>— target {target}ms</span>}
            {target != null && <span style={{ color: 'var(--atlas-warn)' }}>■ warn band</span>}
          </div>
        </div>
        <ResponsiveContainer width="100%" height={160}>
          <LineChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="2 4" stroke={colors.border} />
            <XAxis dataKey="label" {...axis} />
            <YAxis domain={[0, Math.ceil((maxP95 * 1.15) / 50) * 50 || 100]} {...axis} width={44} />
            <Tooltip {...tooltip} />
            {target != null && <ReferenceLine y={target * 0.8} stroke="var(--atlas-warn)" strokeDasharray="4 4" strokeWidth={1} strokeOpacity={0.5} />}
            {target != null && <ReferenceLine y={target} stroke="var(--atlas-bad)" strokeDasharray="4 4" strokeWidth={1} />}
            <Line type="linear" dataKey="p95" name="p95 ms" stroke={colors.text} strokeWidth={1.5} dot={{ r: 3, fill: colors.text }} isAnimationActive={false} connectNulls />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: 16 }}>
        <div className="atlas-card" style={{ padding: '20px 20px 12px' }}>
          <SectionLabel style={{ marginBottom: 14 }}>Requests per Second</SectionLabel>
          <ResponsiveContainer width="100%" height={120}>
            <LineChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
              <CartesianGrid strokeDasharray="2 4" stroke={colors.border} />
              <XAxis dataKey="label" {...axis} />
              <YAxis {...axis} width={36} />
              <Tooltip {...tooltip} />
              <Line type="linear" dataKey="requested" stroke={colors.textMuted} strokeWidth={1} dot={false} strokeDasharray="4 2" name="Requested" isAnimationActive={false} connectNulls />
              <Line type="linear" dataKey="achieved" stroke={colors.text} strokeWidth={1.5} dot={{ r: 2 }} name="Achieved" isAnimationActive={false} connectNulls />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="atlas-card" style={{ padding: '20px 20px 12px' }}>
          <SectionLabel style={{ marginBottom: 14 }}>Error Rate (%)</SectionLabel>
          <ResponsiveContainer width="100%" height={120}>
            <LineChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
              <CartesianGrid strokeDasharray="2 4" stroke={colors.border} />
              <XAxis dataKey="label" {...axis} />
              <YAxis {...axis} width={36} />
              {errBudget != null && <ReferenceLine y={errBudget} stroke="var(--atlas-bad)" strokeDasharray="4 4" strokeWidth={1} />}
              <Tooltip {...tooltip} />
              <Line type="linear" dataKey="errPct" stroke="var(--atlas-bad)" strokeWidth={1.5} dot={{ r: 2 }} name="Error %" isAnimationActive={false} connectNulls />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
