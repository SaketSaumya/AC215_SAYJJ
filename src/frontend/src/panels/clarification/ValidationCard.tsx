// Owner: Jiaqing (Remi). Request Validator result: ACCEPTED / BLOCKED (fixable, back to the user) / REJECTED.
import { useTheme } from '../../context/ThemeContext';
import { SectionLabel } from '../../components/ui';
import type { Validation } from '../../api/types';

export function ValidationCard({ validation }: { validation: Validation | null | undefined }) {
  const { colors } = useTheme();
  if (!validation) return null;
  const color = validation.status === 'ACCEPTED' ? 'var(--atlas-ok)' : validation.status === 'BLOCKED' ? 'var(--atlas-warn)' : 'var(--atlas-bad)';
  return (
    <div style={{ marginBottom: 20, padding: '12px 16px', background: `color-mix(in srgb, ${color} 7%, transparent)`, borderRadius: 'var(--sketch-radius-sm)', border: `1.5px solid color-mix(in srgb, ${color} 35%, transparent)` }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 12, color, fontFamily: 'var(--font-mono)' }}>
        {validation.status === 'ACCEPTED' ? '✓' : '⚠'} Request Validator: {validation.status}
        {validation.status === 'ACCEPTED' && <span style={{ color: colors.textMuted }}>· schema, scope, limits and budget checks passed</span>}
      </div>
      {validation.issues.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <SectionLabel style={{ fontSize: 10, marginBottom: 6 }}>Issues</SectionLabel>
          {validation.issues.map((issue, i) => (
            <div key={i} style={{ fontSize: 12, color: colors.text, padding: '4px 0', display: 'flex', gap: 10 }}>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color, minWidth: 140 }}>{issue.code}</span>
              <span>
                {issue.field && <span style={{ fontFamily: 'var(--font-mono)', color: colors.textMuted }}>{issue.field}: </span>}
                {issue.message}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
