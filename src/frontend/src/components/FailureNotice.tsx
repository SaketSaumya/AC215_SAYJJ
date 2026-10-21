import type { Explanation } from '../lib/readable';
import { useTheme } from '../context/ThemeContext';

export function FailureNotice({ problems, compact = false }: { problems: Explanation[]; compact?: boolean }) {
  const { colors } = useTheme();
  if (!problems.length) return null;
  return <div aria-label="Result explanations" style={{ margin: '10px 0', display: 'grid', gap: 8 }}>
    {problems.map((p, i) => <div key={`${p.title}-${i}`} style={{ borderLeft: '3px solid #F2A93B', background: colors.surface2, padding: compact ? '8px 10px' : '14px 18px', fontFamily: 'Inter, sans-serif', fontSize: compact ? 12 : 14, lineHeight: 1.6, whiteSpace: 'normal', minWidth: compact ? 220 : undefined, maxWidth: compact ? 380 : undefined }}>
      <strong style={{ color: colors.text }}>{p.title}</strong>
      <div style={{ color: colors.text }}>{p.reason}</div>
      {p.next && <div style={{ color: colors.textMuted, marginTop: 4 }}>Next: {p.next}</div>}
      {p.technical && <details style={{ marginTop: 6, color: colors.textMuted }} onClick={e => e.stopPropagation()}>
        <summary style={{ cursor: 'pointer' }}>Technical details</summary>
        <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 11, marginBottom: 0 }}>{p.technical}</pre>
      </details>}
    </div>)}
  </div>;
}
