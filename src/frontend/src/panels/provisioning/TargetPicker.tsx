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
      <span style={{ fontSize: 11, color: colors.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: 'Playfair Display, serif' }}>
        Approved targets
      </span>
      {items.map(t => {
        const on = selected === t.id;
        return (
          <button
            key={t.id}
            onClick={() => onPick(t.target, t.id)}
            style={{
              all: 'unset', cursor: 'pointer', fontSize: 12, fontFamily: 'JetBrains Mono, monospace', padding: '4px 12px', borderRadius: 3,
              color: on ? '#2FD37A' : colors.text, background: on ? 'rgba(47,211,122,0.08)' : colors.surface,
              border: `1px solid ${on ? 'rgba(47,211,122,0.35)' : colors.borderStrong}`,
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
