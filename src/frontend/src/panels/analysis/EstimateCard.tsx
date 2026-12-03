// Owner: Yuanke. Capacity interval from valid evidence: highest passing rate .. lowest failing rate (estimate.py).
import { useTheme } from '../../context/ThemeContext';
import { MONO, SectionLabel } from '../../components/ui';
import { num, pct } from '../../lib/format';
import type { Estimate } from '../../api/types';

export function EstimateCard({ estimate, precision = 0.1, compact }: { estimate?: Estimate | null; precision?: number; compact?: boolean }) {
  const { colors } = useTheme();
  const c = estimate?.capacity;
  const lower = c?.lower_rps ?? null;
  const upper = c?.upper_rps ?? null;
  const width = c?.relative_width ?? null;
  const met = width != null && width <= precision;
  const scaleMax = Math.max(upper ?? 0, lower ?? 0) * 1.25 || 1;

  return (
    <div className="atlas-card" style={{ padding: compact ? '14px 18px' : '18px 22px', borderColor: met ? 'color-mix(in srgb, var(--atlas-ok) 30%, transparent)' : undefined }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <SectionLabel>Capacity Estimate</SectionLabel>
        <span style={{ fontFamily: MONO, fontSize: 11, color: met ? 'var(--atlas-ok)' : colors.textMuted }}>
          {width == null ? `target width ≤ ${pct(precision, 0)}` : `width ${pct(width, 1)} ${met ? '≤' : '>'} ${pct(precision, 0)}`}
        </span>
      </div>
      <div style={{ fontFamily: MONO, fontSize: compact ? 20 : 24, color: colors.text, marginBottom: 10 }}>
        {lower != null && upper != null ? (
          <>≈ {num(c?.point_rps, 1)} <span style={{ fontSize: 12, color: colors.textMuted }}>req/s</span></>
        ) : lower != null ? (
          <>≥ {num(lower)} <span style={{ fontSize: 12, color: colors.textMuted }}>req/s (no failing rate yet)</span></>
        ) : (
          <span style={{ fontSize: 14, color: colors.textMuted }}>No valid evidence yet</span>
        )}
      </div>
      <div style={{ position: 'relative', height: 8, background: colors.border, borderRadius: 4, overflow: 'hidden' }}>
        {lower != null && (
          <div
            style={{
              position: 'absolute', left: `${(lower / scaleMax) * 100}%`,
              width: upper != null ? `${((upper - lower) / scaleMax) * 100}%` : '2px',
              top: 0, bottom: 0, background: met ? 'var(--atlas-ok)' : 'var(--atlas-warn)', opacity: 0.8, minWidth: 2,
            }}
          />
        )}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6, fontFamily: MONO, fontSize: 10, color: colors.textMuted }}>
        <span>pass ≤ {num(lower)}</span>
        <span>{c?.valid_experiments ?? 0} valid experiments</span>
        <span>fail ≥ {num(upper)}</span>
      </div>
    </div>
  );
}
