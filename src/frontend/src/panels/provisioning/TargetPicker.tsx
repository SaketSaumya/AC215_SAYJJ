// Owner: Akul. Approved targets (GET /api/v1/targets): the shared QuickPizza seed plus every image the user has approved a campaign for.
import { useTheme } from '../../context/ThemeContext';
import { usePoll } from '../../api/hooks';
import { provisioningApi } from '../../api/provisioning';
import type { Target } from '../../api/types';

export function TargetPicker({ onPick, selected }: { onPick: (target: Target, id: string) => void; selected?: string }) {
  const { colors } = useTheme();
  const targets = usePoll(provisioningApi.targets, null, []);
  const items = targets.data?.items ?? [];
  if (!items.length) return null;
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
      <span style={{ fontSize: 14, color: colors.textMuted, letterSpacing: '0.02em', fontFamily: 'var(--font-display)' }}>
        Approved targets
      </span>
      {items.map(t => {
        const on = selected === t.id;
        return (
          <button
            key={t.id}
            onClick={() => onPick(t.target, t.id)}
            style={{
              all: 'unset', cursor: 'pointer', fontSize: 12, fontFamily: 'var(--font-mono)', padding: '4px 12px', borderRadius: 3,
              color: on ? 'var(--atlas-ok)' : colors.text, background: on ? 'color-mix(in srgb, var(--atlas-ok) 8%, transparent)' : colors.surface,
              border: `1px solid ${on ? 'color-mix(in srgb, var(--atlas-ok) 35%, transparent)' : colors.borderStrong}`,
            }}
            title={t.target.image ?? t.target.url ?? ''}
          >
            {on ? '✓ ' : ''}
            {t.name}
            {t.approved && <span style={{ color: colors.textMuted }}> · approved</span>}
          </button>
        );
      })}
    </div>
  );
}
