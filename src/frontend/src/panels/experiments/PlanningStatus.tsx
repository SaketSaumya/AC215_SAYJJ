// Owner: Lareina (Jiayu). Branch A of the current round: Planning Agent proposes → Policy Validator authorizes.
import { useTheme } from '../../context/ThemeContext';
import type { RoundState } from '../../api/types';

const STEPS = ['PLANNING', 'POLICY_CHECK', 'AUTHORIZED'];
const LABEL: Record<string, string> = { PLANNING: 'Plan', POLICY_CHECK: 'Policy', AUTHORIZED: 'Authorized' };

export function PlanningStatus({ round }: { round: RoundState | null }) {
  const { colors } = useTheme();
  if (!round) return null;
  const state = round.planning === 'DEFERRED' ? 'POLICY_CHECK' : round.planning;
  const at = STEPS.indexOf(state);
  const load = round.authorized_plan?.experiment_spec?.load;
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, fontFamily: 'var(--font-mono)', color: colors.textMuted, flexWrap: 'wrap' }}>
      <span style={{ color: colors.text }}>A · plan</span>
      {STEPS.map((s, i) => (
        <span key={s} style={{ color: i < at || state === 'AUTHORIZED' ? 'var(--atlas-ok)' : i === at ? colors.text : colors.textMuted }}>
          {i > 0 && <span style={{ color: colors.border }}>— </span>}
          {i < at || state === 'AUTHORIZED' ? '✓ ' : ''}
          {LABEL[s]}
        </span>
      ))}
      {round.planning === 'DEFERRED' && <span style={{ color: 'var(--atlas-warn)' }}>· deferred (capacity busy)</span>}
      {(round.planning === 'STOPPED' || round.planning === 'FAILED') && <span style={{ color: 'var(--atlas-warn)' }}>· {round.planning}</span>}
      {load?.rate_rps != null && (
        <span>
          · {load.rate_rps} req/s × {load.duration_seconds ?? '?'}s
          {load.warmup_seconds ? ` (+${load.warmup_seconds}s warm-up)` : ''}
        </span>
      )}
    </div>
  );
}
