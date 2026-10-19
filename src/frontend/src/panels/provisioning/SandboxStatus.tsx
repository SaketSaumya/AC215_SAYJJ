// Owner: Akul. Branch B of the current round: Provisioning Agent → worker authorize → deploy → ready.
import { useTheme } from '../../context/ThemeContext';
import type { RoundState } from '../../api/types';

const STEPS = ['GENERATING', 'VALIDATING', 'DEPLOYING', 'READY'];
const LABEL: Record<string, string> = {
  GENERATING: 'Compose file',
  VALIDATING: 'Authorize',
  DEPLOYING: 'Deploy',
  READY: 'Ready',
};

export function SandboxStatus({ round }: { round: RoundState | null }) {
  const { colors } = useTheme();
  if (!round) return null;
  const state = round.provisioning;
  const at = STEPS.indexOf(state);
  const failed = state === 'FAILED' || state === 'CANCELLED';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, fontFamily: 'JetBrains Mono, monospace', color: colors.textMuted, flexWrap: 'wrap' }}>
      <span style={{ color: colors.text }}>B · sandbox</span>
      {STEPS.map((s, i) => (
        <span key={s} style={{ color: failed ? '#E0303F' : i < at || state === 'READY' ? '#2FD37A' : i === at ? colors.text : colors.textMuted }}>
          {i > 0 && <span style={{ color: colors.border }}>— </span>}
          {i < at || state === 'READY' ? '✓ ' : ''}
          {LABEL[s]}
        </span>
      ))}
      {failed && <span style={{ color: '#E0303F' }}>· {state}</span>}
      {round.provision_attempt && round.provision_attempt > 1 && <span>· attempt {round.provision_attempt}</span>}
      {round.service_endpoint && <span title="Docker-network address used by the load generator">· {round.service_endpoint}</span>}
    </div>
  );
}
