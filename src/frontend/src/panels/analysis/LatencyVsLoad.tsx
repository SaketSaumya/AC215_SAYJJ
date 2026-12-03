// Owner: Yuanke. Latency vs offered load from evidence, with the SLO target and the breaking point.
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel, chartAxis, chartTooltip } from '../../components/ui';
import { p95Of, sloVerdict, evidenceUsable } from '../../lib/campaign';
import type { Experiment } from '../../api/types';

export function LatencyVsLoad({ experiments, target, breakingRps }: { experiments: Experiment[]; target?: number | null; breakingRps?: number | null }) {
  const { colors } = useTheme();
  const data = experiments
    .filter(x => evidenceUsable(x.evidence) && x.evidence?.offered_rps != null && p95Of(x.evidence) != null)
    .map(x => ({ rps: x.evidence!.offered_rps!, p95: p95Of(x.evidence)!, verdict: sloVerdict(x.evidence) }))
    .sort((a, b) => a.rps - b.rps);
  const maxY = Math.max(target ?? 0, ...data.map(d => d.p95));
  const top = Math.min(maxY * 1.1, (target ?? maxY) * 3) || 100;

  const Dot = (props: { cx?: number; cy?: number; payload?: { rps: number; verdict: string | null } }) => {
    const { cx, cy, payload } = props;
    if (cx == null || cy == null || !payload) return null;
    const isBreak = breakingRps != null && payload.rps === breakingRps;
    const fill = payload.verdict === 'FAIL' ? 'var(--atlas-bad)' : 'var(--atlas-ok)';
    return (
      <g>
        <circle cx={cx} cy={Math.min(cy, 9999)} r={isBreak ? 6 : 3.5} fill={fill} />
        {isBreak && (
          <text x={cx + 10} y={cy - 8} fontSize={9} fill="var(--atlas-bad)" fontFamily="JetBrains Mono">
            Breaking point
          </text>
        )}
      </g>
    );
  };

  return (
    <div className="atlas-card" style={{ padding: '20px 20px 14px', marginBottom: 24 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <SectionLabel>Latency vs Load</SectionLabel>
        <div style={{ display: 'flex', gap: 18, fontSize: 11, fontFamily: 'var(--font-mono)' }}>
          <span style={{ color: colors.text }}>— p95</span>
          <span style={{ color: 'var(--atlas-ok)' }}>● pass</span>
          <span style={{ color: 'var(--atlas-bad)' }}>● fail</span>
          {target != null && <span style={{ color: 'var(--atlas-bad)' }}>— target {target}ms</span>}
        </div>
      </div>
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="2 4" stroke={colors.border} />
          <XAxis dataKey="rps" type="number" domain={['dataMin', 'dataMax']} {...chartAxis(colors)} label={{ value: 'req/s', position: 'insideBottomRight', offset: -2, fontSize: 11, fill: colors.textMuted }} />
          <YAxis domain={[0, Math.ceil(top / 50) * 50]} allowDataOverflow {...chartAxis(colors)} width={44} label={{ value: 'ms', angle: -90, position: 'insideLeft', fontSize: 11, fill: colors.textMuted }} />
          <Tooltip {...chartTooltip(colors)} labelFormatter={v => `${v} req/s`} />
          {target != null && <ReferenceArea y1={target * 0.8} y2={target} fill="var(--atlas-warn)" fillOpacity={0.06} />}
          {target != null && <ReferenceLine y={target} stroke="var(--atlas-bad)" strokeDasharray="4 4" strokeWidth={1.5} />}
          <Line type="linear" dataKey="p95" name="p95 ms" stroke={colors.text} strokeWidth={1.5} dot={<Dot />} activeDot={{ r: 4 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
